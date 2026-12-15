"""Summarizes session logs (session_logs/<id>.jsonl) into one table, one column per session.

Usage: python scripts/summarize_session_logs.py [log_dir] [--dwell 3] [--out summary.csv]

Only events between "Start T1" and "Finish" are used. The log keeps durations, so --dwell
(seconds) can be changed without repeating a session.
"""
import argparse
import csv
import json
import pathlib
import statistics
import sys

AREAS = ("map", "stepwise", "chat", "sources_and_controls")
BASE_SCALE = 32


def read_events(path):
    """Events in order, without the duplicates that a retried upload leaves."""
    events = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            event = json.loads(line)
            events[(event["load"], event["n"])] = event
    return sorted(events.values(), key=lambda e: (e["t"], e["n"]))


def tasks_window(events):
    """Start of T1, start of T2, and the end. An unfinished session ends at its last event."""
    at = {e["to"]: e["t"] for e in events if e["type"] == "phase"}
    if "T1" not in at:
        return None
    return at["T1"], at.get("T2"), at.get("done", events[-1]["t"])


def scale_at(events, t):
    """Scale in use at time t."""
    return next((e["to"] for e in reversed(events) if e["type"] == "scale" and e["t"] <= t), BASE_SCALE)


def count_scale_changes(events, start, end, first_scale, dwell_ms, used_at):
    """Moves to another scale that the expert kept for dwell_ms and then worked at.

    Dragging passes through many values, and a wrong value is slid back at once. Neither counts.
    """
    moves = [e for e in events if e["type"] == "scale"]
    current, changes, scales = first_scale, 0, {first_scale}
    for move, following in zip(moves, moves[1:] + [{"t": end}]):
        stayed = following["t"] - move["t"] >= dwell_ms
        worked = any(move["t"] <= t <= following["t"] for t in used_at)
        if stayed and worked and move["to"] != current:
            current = move["to"]
            changes += 1
            scales.add(current)
    return changes, sorted(scales)


def opened_sources(events, end, dwell_ms):
    """MSU -> time at which its source paragraph had been open for dwell_ms."""
    opened, seen = {}, {}

    def close(key, t):
        since, ids = opened.pop(key)
        if t - since >= dwell_ms:
            for i in ids:
                seen.setdefault(i, since + dwell_ms)

    for e in events:
        if e["type"] == "source_open" and e["has_text"]:
            opened[(e["link"], e["step"], tuple(e["msu_ids"]))] = (e["t"], e["msu_ids"])
        elif e["type"] == "source_close":
            key = (e["link"], e["step"], tuple(e["msu_ids"]))
            if key in opened:
                close(key, e["t"])
        elif e["type"] == "card_closed":
            for key in [k for k in opened if k[:2] == (e["link"], e["step"])]:
                close(key, e["t"])
        elif e["type"] == "page_load":
            for key in list(opened):
                close(key, e["t"])
    for key in list(opened):
        close(key, end)
    return seen


def final_synthesis(events):
    """The last synthesis of the step titled "Final: ...", or the last synthesis of all."""
    titles = {e["step"]: e["title"] for e in events if e["type"] == "step_title"}
    done = [e for e in events if e["type"] == "synthesis"]
    final = [e for e in done if titles.get(e["step"], "").lower().lstrip().startswith("final")]
    return (final or done or [None])[-1]


def count_steps(events):
    """Saved steps. A repeated Save of the same selection counts once, and a step that was
    closed without checking or synthesizing anything does not count."""
    worked = {e["step"] for e in events if e["type"] in ("msu_check", "synthesis", "source_open")}
    closed = {e["step"] for e in events if e["type"] == "card_closed" and e["last"]}
    kept = {}
    for e in events:
        if e["type"] == "step_saved" and (e["step"] not in closed or e["step"] in worked):
            kept[(frozenset(e["msu_ids"]), frozenset(l["id"] for l in e["links"]))] = e["step"]
    return len(kept)


def count_flights(events):
    """Finished Flights, without those deleted before they were ever saved."""
    drawn = {e["id"] for e in events if e["type"] == "flight" and e["hsus"] >= 2}
    deleted = {e["id"] for e in events if e["type"] == "flight_deleted"}
    saved = {l["id"] for e in events if e["type"] == "step_saved" for l in e["links"]}
    return len(drawn - (deleted - saved))


def summarize(path, dwell):
    everything = read_events(path)
    window = tasks_window(everything)
    if window is None:
        return None
    start, t2, end = window
    dwell_ms = dwell * 1000
    events = [e for e in everything if start <= e["t"] <= end]
    of = lambda *types: [e for e in events if e["type"] in types]

    inspected = [e for e in of("hsu_hover") if e["ready_ms"] >= dwell_ms]
    hsus = {(e["scale"], frozenset(e["msu_ids"])): e for e in inspected}
    read_ms, read_at = {}, {}
    for e in of("msu_read"):
        for i, ms in e["ms"].items():
            read_ms[i] = read_ms.get(i, 0) + ms
            if read_ms[i] >= dwell_ms:
                read_at.setdefault(i, e["t"])
    read = set(read_at) | {i for e in of("msu_hover") if e["ready_ms"] >= dwell_ms for i in e["msu_ids"]}
    read |= {i for e in of("msu_check") if e["on"] and e["by"] == "expert" for i in e["msu_ids"]}

    synthesis = final_synthesis(events)
    retained = set(synthesis["msu_ids"]) if synthesis else set()
    sources = opened_sources(events, end, dwell_ms)

    # An MSU came from Chat if Chat proposed its HSU before the expert had inspected or selected it.
    proposed, found = {}, {}
    for e in events:
        if e["type"] == "candidates":
            target = proposed
        elif e["type"] == "select" or (e["type"] == "hsu_hover" and e["ready_ms"] >= dwell_ms):
            target = found
        else:
            continue
        for i in e["msu_ids"]:
            target.setdefault(i, e["t"])
    from_chat = {i for i in retained if i in proposed and proposed[i] <= found.get(i, end)}

    # Share of multi-paper HSUs among those the expert chose, against the share on the same map.
    own = [e for e in hsus.values()
           if e["map_hsus"] and not any(proposed.get(i, end) <= e["t"] for i in e["msu_ids"])]
    chosen = 100 * sum(e["papers"] > 1 for e in own) / len(own) if own else None
    on_map = 100 * statistics.mean(e["map_multi_paper_hsus"] / e["map_hsus"] for e in own) if own else None

    used_at = [e["t"] for e in inspected + of("select", "candidates", "flight", "step_saved")]
    changes, scales = count_scale_changes(events, start, end, scale_at(everything, start), dwell_ms, used_at)

    dropped = {i for e in of("msu_check") if not e["on"] for i in e["msu_ids"] if sources.get(i, end) < e["t"]}
    chats = of("chat")
    area = {a: sum(e["ms"].get(a, 0) for e in of("area_time")) for a in AREAS}
    active = sum(area.values())
    waits = [e["ms"] / 1000 for e in chats if e["outcome"] == "find_hsus"]
    tasks = lambda *names: sum(e["task"] in names and e["ok"] for e in of("llm"))
    number = lambda x, digits=0: "" if x is None else round(x, digits) if digits else round(x)

    return {
        "Time, T1 + T2 (min)": number((end - start) / 60000, 1),
        "Time, T1 (min)": number((t2 - start) / 60000, 1) if t2 else "",
        "Time, T2 (min)": number((end - t2) / 60000, 1) if t2 else "",
        "HSUs inspected": len(hsus),
        "MSUs read": len(read),
        "MSUs retained in the final synthesis": len(retained),
        "Retained MSUs with the source opened": len(retained & set(sources)),
        "Scale changes": changes,
        "Scales used": " ".join(str(s) for s in scales),
        "Flights": count_flights(events),
        "Saved steps": count_steps(events),
        "Chat requests": len([e for e in chats if e["outcome"] != "error"]),
        "  find HSUs": sum(e["outcome"] == "find_hsus" for e in chats),
        "  filter MSUs": sum(e["outcome"] == "filter_msus" for e in chats),
        "  change the display": sum(e["outcome"] == "display" for e in chats),
        "  ask a question": sum(e["outcome"] == "answer" for e in chats),
        "Retained MSUs found on the map": len(retained - from_chat),
        "Retained MSUs proposed by Chat": len(from_chat),
        "Multi-paper HSUs among those inspected (%)": number(chosen),
        "Multi-paper HSUs on the same maps (%)": number(on_map),
        "MSUs dropped after reading the source": len(dropped),
        "Active time on the map (%)": number(100 * area["map"] / active) if active else "",
        "Active time in Stepwise (%)": number(100 * area["stepwise"] / active) if active else "",
        "Active time in Chat (%)": number(100 * area["chat"] / active) if active else "",
        "Median wait for candidate HSUs (s)": number(statistics.median(waits), 1) if waits else "",
        "LLM requests: HSU summaries": tasks("hsu_hover_summary"),
        "LLM requests: syntheses": tasks("msu_summary"),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("logs", nargs="?", default=str(pathlib.Path(__file__).resolve().parents[1] / "session_logs"))
    parser.add_argument("--dwell", type=float, default=3, help="seconds that count as looking (default 3)")
    parser.add_argument("--out", help="also write the table to this CSV file")
    args = parser.parse_args()

    sessions = {}
    for path in sorted(pathlib.Path(args.logs).glob("*.jsonl")):
        result = summarize(path, args.dwell)
        if result is None:
            print(f"{path.stem}: skipped, T1 was never started", file=sys.stderr)
        else:
            sessions[path.stem] = result
    if not sessions:
        sys.exit("No session with a started T1 was found.")
    rows = [["Measure", *sessions]]
    rows += [[name, *(s[name] for s in sessions.values())] for name in next(iter(sessions.values()))]
    widths = [max(len(str(row[i])) for row in rows) for i in range(len(rows[0]))]
    for row in rows:
        print("  ".join(str(cell).ljust(width) for cell, width in zip(row, widths)).rstrip())
    if args.out:
        with open(args.out, "w", encoding="utf-8-sig", newline="") as f:
            csv.writer(f).writerows(rows)


if __name__ == "__main__":
    main()

# services/session_log.py
"""Appends the events of an opt-in session (/?study=<id>) to session_logs/<id>.jsonl."""
import json
import os
import pathlib
import re

from flask import Blueprint, abort, jsonify, request

LOG_DIR = pathlib.Path(os.getenv("SESSION_LOG_DIR") or pathlib.Path(__file__).resolve().parents[1] / "session_logs")
SESSION_ID = re.compile(r"[A-Za-z0-9_-]{1,32}")

session_log = Blueprint("session_log", __name__)


@session_log.post("/api/session-log")
def append_events():
    body = request.get_json(force=True, silent=True) or {}
    session, events = str(body.get("session") or ""), body.get("events")
    if not SESSION_ID.fullmatch(session) or not isinstance(events, list):
        abort(400, "A session id and a list of events are required.")
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    with open(LOG_DIR / f"{session}.jsonl", "a", encoding="utf-8") as f:
        f.writelines(json.dumps(event, ensure_ascii=False) + "\n" for event in events)
    return jsonify({"saved": len(events)})

// Opt-in session log. It records only when the page is opened with ?study=<id>, e.g. /?study=E1.
// It stores raw events with their durations. Thresholds are applied afterwards by
// SeSMap-backend/scripts/summarize_session_logs.py, so they can change without new sessions.
import { ref } from 'vue'

const id = new URLSearchParams(window.location.search).get('study') || ''
export const sessionId = /^[A-Za-z0-9_-]{1,32}$/.test(id) ? id : ''

const PHASE_KEY = `sesmap-log-phase:${sessionId}`
const UNSENT_KEY = `sesmap-log-unsent:${sessionId}`
const FLUSH_MS = 3000
// After this long without mouse or keyboard input, time no longer counts as active.
const IDLE_MS = 60000
const AREA_REPORT_MS = 10000

export const sessionPhase = ref(sessionId ? (localStorage.getItem(PHASE_KEY) || 'practice') : '')
export const sessionUnsent = ref(0)

const load = Date.now().toString(36)
let seq = 0
let sending = false
let unsent = []

export function logEvent(type, data = {}) {
  if (!sessionId) return
  unsent.push({ t: Date.now(), load, n: seq++, phase: sessionPhase.value, type, ...data })
  keepUnsent()
}

export function setSessionPhase(phase) {
  if (!sessionId) return
  sessionPhase.value = phase
  localStorage.setItem(PHASE_KEY, phase)
  logEvent('phase', { to: phase })
  flush()
}

function keepUnsent() {
  sessionUnsent.value = unsent.length
  try { localStorage.setItem(UNSENT_KEY, JSON.stringify(unsent)) } catch { /* storage full: events stay in memory */ }
}

async function flush() {
  if (sending || !unsent.length) return
  sending = true
  const batch = unsent.slice()
  try {
    const res = await nativeFetch('/api/session-log', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ session: sessionId, events: batch })
    })
    if (!res.ok) throw new Error(`Session log was not saved (${res.status})`)
    unsent = unsent.slice(batch.length)
    keepUnsent()
  } catch (err) {
    console.warn('[sessionLog] events kept for the next attempt:', err)
  } finally {
    sending = false
  }
}

const nativeFetch = window.fetch.bind(window)

// Times every LLM request by task, without touching the code that sends it.
function timeLlmRequests() {
  window.fetch = async (input, init) => {
    const url = typeof input === 'string' ? input : input?.url || ''
    if (!url.startsWith('/api/query')) return nativeFetch(input, init)
    let task = 'chat'
    try { task = JSON.parse(init?.body || '{}').task || 'chat' } catch { /* not JSON */ }
    const started = performance.now()
    const done = ok => logEvent('llm', { task, ok, ms: Math.round(performance.now() - started) })
    try {
      const res = await nativeFetch(input, init)
      done(res.ok)
      return res
    } catch (err) {
      done(false)
      throw err
    }
  }
}

function areaOf(target) {
  const el = target?.closest ? target : null
  if (!el) return null
  if (el.closest('.col-center, #hex-tip')) return 'map'
  if (el.closest('.col-right')) return 'stepwise'
  if (el.closest('.lp-chat')) return 'chat'
  if (el.closest('.col-left')) return 'sources_and_controls'
  return null
}

// Seconds spent in each area, from the last mouse or keyboard action.
function timeAreas() {
  let area = null
  let lastInput = 0
  let lastTick = performance.now()
  let spent = {}
  const onInput = event => {
    lastInput = performance.now()
    area = areaOf(event.target) || area
  }
  ;['pointermove', 'pointerdown', 'wheel', 'keydown'].forEach(name =>
    document.addEventListener(name, onInput, { capture: true, passive: true }))
  setInterval(() => {
    const now = performance.now()
    const elapsed = now - lastTick
    lastTick = now
    if (area && document.visibilityState === 'visible' && now - lastInput < IDLE_MS) {
      spent[area] = (spent[area] || 0) + elapsed
    }
  }, 1000)
  const report = () => {
    if (!Object.keys(spent).length) return
    logEvent('area_time', { ms: Object.fromEntries(Object.entries(spent).map(([k, v]) => [k, Math.round(v)])) })
    spent = {}
  }
  setInterval(report, AREA_REPORT_MS)
  return report
}

if (sessionId) {
  try { unsent = JSON.parse(localStorage.getItem(UNSENT_KEY) || '[]') } catch { unsent = [] }
  timeLlmRequests()
  const reportAreas = timeAreas()
  logEvent('page_load', { url: window.location.pathname })
  setInterval(flush, FLUSH_MS)
  window.addEventListener('pagehide', () => {
    reportAreas()
    navigator.sendBeacon('/api/session-log', new Blob(
      [JSON.stringify({ session: sessionId, events: unsent })], { type: 'application/json' }))
  })
}

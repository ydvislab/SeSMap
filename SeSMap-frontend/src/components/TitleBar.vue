<template>
  <header class="title-bar">
    <div class="title-brand">
      <span class="title-text">Semantic Subspace Map Visual Analytics System (SeSMapVA)</span>
    </div>
    <div v-if="sessionId" class="session-log">
      <span>{{ sessionId }} · {{ PHASES[sessionPhase].label }}</span>
      <span v-if="sessionUnsent > UNSENT_WARNING" class="session-log__warning">{{ sessionUnsent }} events not saved yet</span>
      <button v-if="PHASES[sessionPhase].next" type="button" @click="advance">
        {{ confirming ? 'Click again to confirm' : PHASES[sessionPhase].action }}
      </button>
    </div>
  </header>
</template>

<script setup>
import { ref } from 'vue'
import { sessionId, sessionPhase, sessionUnsent, setSessionPhase } from '../lib/sessionLog'

const PHASES = {
  practice: { label: 'Practice', action: 'Start T1', next: 'T1' },
  T1: { label: 'Recording T1', action: 'Start T2', next: 'T2' },
  T2: { label: 'Recording T2', action: 'Finish', next: 'done' },
  done: { label: 'Finished' }
}
const UNSENT_WARNING = 200
const CONFIRM_MS = 4000

// The phase cannot go back, so a single accidental click must not change it.
const confirming = ref(false)
function advance() {
  if (!confirming.value) {
    confirming.value = true
    setTimeout(() => { confirming.value = false }, CONFIRM_MS)
    return
  }
  confirming.value = false
  setSessionPhase(PHASES[sessionPhase.value].next)
}
</script>

<style>
.title-bar {
  height: var(--titlebar-h);
  position: relative;
  overflow: hidden;
  background:
    linear-gradient(112deg,
      #2d4f86 0%,
      #32789a 25%,
      #3f9f8a 48%,
      #c69b3f 72%,
      #bf5a7b 100%
    );
  color: #fff;
  display: flex;
  align-items: center;
  justify-content: flex-start;
  padding: 0 24px;
  border-bottom: 1px solid rgba(255,255,255,.18);
  box-shadow: inset 0 1px 0 rgba(255,255,255,.18), 0 1px 8px rgba(17,24,39,.18);
  font-family: var(--app-font);
}
.title-bar::before{
  content:"";
  position:absolute;
  inset:0;
  background:
    radial-gradient(ellipse at 18% 18%, rgba(171,232,224,.24), transparent 38%),
    radial-gradient(ellipse at 52% 82%, rgba(255,227,129,.20), transparent 40%),
    radial-gradient(ellipse at 84% 24%, rgba(255,161,188,.22), transparent 38%),
    linear-gradient(180deg, rgba(255,255,255,.08) 0%, rgba(255,255,255,.035) 46%, rgba(0,0,0,.045) 100%);
  mix-blend-mode: screen;
  opacity:.72;
  pointer-events:none;
}
.title-brand{
  position: relative;
  z-index: 1;
  display:flex;
  align-items:center;
  gap:12px;
  white-space:nowrap;
}
.session-log{
  position: relative;
  z-index: 1;
  margin-left: auto;
  display:flex;
  align-items:center;
  gap:12px;
  font-size: 13px;
}
.session-log__warning{ color:#ffe08a; }
.session-log button{
  border: 1px solid rgba(255,255,255,.6);
  border-radius: 6px;
  background: rgba(255,255,255,.16);
  color: #fff;
  padding: 3px 10px;
  cursor: pointer;
}
.title-text{
  font-family: "Trebuchet MS", "Avenir Next", var(--app-font);
  font-size: 21px;
  line-height: 1;
  font-weight: 800;
  letter-spacing: .2px;
  color: transparent;
  background: linear-gradient(90deg, #ffffff 0%, #ccfff5 38%, #fff5bd 70%, #ffd4df 100%);
  -webkit-background-clip: text;
  background-clip: text;
  text-shadow: 0 2px 14px rgba(255,255,255,.2);
  filter: drop-shadow(0 2px 4px rgba(0,0,0,.18));
}
</style>

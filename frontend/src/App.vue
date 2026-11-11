<template>
  <div class="app-shell">
    <header class="app-header">
      <div class="app-banner">
        <span class="demo-pill">Trip Planner Demo</span>
        <h1 class="app-title">智能旅行助手</h1>
        <nav class="app-tabs">
          <RouterLink to="/" class="app-tab" exact-active-class="app-tab--active">规划</RouterLink>
          <a :href="resultLink" :class="['app-tab', { 'app-tab--disabled': !lastTripId, 'app-tab--active': isResult }]" @click.prevent="goResult">结果</a>
          <RouterLink to="/history" class="app-tab" active-class="app-tab--active">历史</RouterLink>
        </nav>
      </div>
    </header>
    <main class="page-content">
      <RouterView />
    </main>
    <footer class="app-footer">
      智旅云图 · LLM 规划 + CP-SAT 可行性校验 · 全国 372 城
    </footer>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

const route = useRoute()
const router = useRouter()
const lastTripId = ref('')

const resultLink = computed(() => (lastTripId.value ? `/result/${lastTripId.value}` : '#'))
const isResult = computed(() => route.path.startsWith('/result'))

function syncLastTrip() {
  const id = localStorage.getItem('last_trip_id') || ''
  if (id) lastTripId.value = id
}

function goResult() {
  if (lastTripId.value) router.push(`/result/${lastTripId.value}`)
}

watch(() => route.fullPath, syncLastTrip)
onMounted(syncLastTrip)
</script>

<style>
:root {
  --violet-900: #3f3570;
  --violet-700: #5b4bb8;
  --violet-500: #7a66df;
  --violet-300: #b7a9f4;
  --violet-100: #ece7ff;
  --purple-card: linear-gradient(135deg, #8f7ee9 0%, #7763d9 100%);
  --ios-bg: #f1edff;
  --ios-text: #312b4d;
  --ios-subtext: #8b84a6;
  --ios-border: rgba(93, 78, 175, 0.10);
  --ios-blue: #6b57d6;
  --ios-green: #2fae78;
  --ios-orange: #e8973a;
  --ios-red: #e05b72;
}
* { box-sizing: border-box; }
html { scroll-behavior: smooth; }
body {
  margin: 0;
  min-width: 320px;
  font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", "PingFang SC", "Microsoft YaHei", sans-serif;
  color: var(--ios-text);
  background:
    radial-gradient(circle at 8% 8%, rgba(186, 170, 255, 0.45), transparent 34%),
    radial-gradient(circle at 92% 20%, rgba(206, 190, 255, 0.38), transparent 38%),
    radial-gradient(circle at 40% 100%, rgba(224, 213, 255, 0.5), transparent 45%),
    linear-gradient(160deg, #f7f3ff 0%, #ece6ff 45%, #f5f1ff 100%);
  -webkit-font-smoothing: antialiased;
}
a { color: var(--ios-blue); text-decoration: none; }

.app-shell { min-height: 100vh; display: flex; flex-direction: column; position: relative; }
.app-header { width: 100%; max-width: 1280px; margin: 0 auto; padding: 20px 20px 0; }
.app-banner {
  background: linear-gradient(130deg, #9d8df1 0%, #7e69df 52%, #6a55ce 100%);
  border-radius: 24px;
  padding: 18px 24px 20px;
  color: #fff;
  text-align: center;
  box-shadow: 0 14px 34px rgba(103, 82, 202, 0.30);
  position: relative;
  overflow: hidden;
}
.app-banner::after {
  content: ""; position: absolute; inset: auto -10% -70% 40%;
  height: 160px; border-radius: 50%; background: rgba(255, 255, 255, 0.10);
  filter: blur(2px); pointer-events: none;
}
.demo-pill {
  display: inline-flex; align-items: center; justify-content: center;
  padding: 3px 12px; border-radius: 999px; font-size: 12px;
  background: rgba(255, 255, 255, 0.16); border: 1px solid rgba(255, 255, 255, 0.36);
  color: rgba(255, 255, 255, 0.92);
}
.app-title { margin: 8px 0 12px; font-size: 32px; font-weight: 700; letter-spacing: 5px; }
.app-tabs {
  display: inline-flex; gap: 4px; padding: 4px; border-radius: 999px;
  background: rgba(255, 255, 255, 0.16); border: 1px solid rgba(255, 255, 255, 0.22);
}
.app-tab {
  padding: 6px 22px; border-radius: 999px; font-size: 14px; color: rgba(255, 255, 255, 0.82);
  transition: all 0.18s ease; cursor: pointer;
}
.app-tab--active { background: #fff; color: var(--violet-700); font-weight: 600; box-shadow: 0 3px 10px rgba(45, 30, 100, 0.18); }
.app-tab--disabled { opacity: 0.45; cursor: not-allowed; }
.page-content { flex: 1; width: 100%; max-width: 1280px; margin: 0 auto; padding: 18px 20px 50px; position: relative; z-index: 1; }
.app-footer { text-align: center; font-size: 12px; color: #9a92b5; padding: 4px 20px 28px; }

/* 通用卡片：白底 + 紫色卡片头 */
.ios-card {
  background: #ffffff; border-radius: 16px; padding: 18px;
  box-shadow: 0 8px 24px rgba(98, 79, 182, 0.09);
  border: 1px solid rgba(255, 255, 255, 0.85);
}
.ios-card__header {
  display: flex; align-items: center; justify-content: space-between; gap: 8px;
  margin: -18px -18px 14px; padding: 11px 18px;
  background: var(--purple-card); color: #fff;
  font-size: 15px; font-weight: 600; border-radius: 16px 16px 0 0;
}
.ios-card__header .ios-muted { color: rgba(255, 255, 255, 0.78); }
.ios-label { font-size: 13px; font-weight: 500; color: var(--ios-subtext); display: block; margin-bottom: 6px; }
.ios-input, .ios-select, .ios-textarea {
  width: 100%; padding: 8px 12px; border: 1px solid rgba(107, 87, 214, 0.16); border-radius: 10px;
  background: #faf9ff; font-size: 15px; color: var(--ios-text); outline: none; font-family: inherit;
}
.ios-input, .ios-select { height: 38px; }
.ios-input:focus, .ios-select:focus, .ios-textarea:focus { border-color: var(--violet-500); box-shadow: 0 0 0 3px rgba(122, 102, 223, 0.12); }
.ios-textarea { resize: vertical; }
.ios-btn {
  border: none; border-radius: 10px; padding: 9px 16px; font-size: 14px; font-weight: 500;
  cursor: pointer; transition: all 0.16s ease; font-family: inherit;
}
.ios-btn:active { transform: scale(0.97); }
.ios-btn:disabled { opacity: 0.45; cursor: not-allowed; }
.ios-btn--primary { background: linear-gradient(135deg, #8a77e8, #6e5ad9); color: #fff; box-shadow: 0 4px 12px rgba(110, 90, 217, 0.22); }
.ios-btn--ghost { background: #f1edff; color: var(--violet-700); }
.ios-btn--danger { background: #fdeaee; color: var(--ios-red); }
.ios-btn--sm { padding: 6px 12px; font-size: 13px; }
.ios-chips { display: flex; flex-wrap: wrap; gap: 8px; }
.ios-chip {
  border: 1px solid #e3dcff; border-radius: 999px; padding: 6px 14px; background: #faf9ff;
  font-size: 13px; color: #5f5878; cursor: pointer; transition: all 0.15s ease;
}
.ios-chip--active { border-color: transparent; background: linear-gradient(135deg, #8a77e8, #6e5ad9); color: #fff; }
.ios-muted { color: var(--ios-subtext); font-size: 13px; }
.status-pill { display: inline-flex; align-items: center; gap: 4px; padding: 3px 10px; border-radius: 999px; font-size: 12px; font-weight: 600; background: #f1edff; color: var(--violet-700); }
.status-pill--success { background: #e6f8ef; color: #1f8a5b; }
.status-pill--partial { background: #fff3e2; color: #a86816; }
.status-pill--error { background: #fdecef; color: #b33a51; }
.error-text { color: var(--ios-red); font-size: 13px; margin: 8px 0 0; }

@media (max-width: 768px) {
  .app-header { padding: 12px 12px 0; }
  .app-banner { border-radius: 18px; padding: 14px 14px 16px; }
  .app-title { font-size: 24px; letter-spacing: 3px; }
  .app-tab { padding: 5px 16px; font-size: 13px; }
  .page-content { padding: 14px 12px 36px; }
}

@media print {
  .app-header, .side-nav, .app-footer, .no-print { display: none !important; }
  body { background: #fff; }
  .page-content { max-width: none; padding: 0; }
  .result-shell { display: block; }
  .result-grid { display: block; }
  .ios-card { break-inside: avoid; box-shadow: none; border: 1px solid #ddd; margin-bottom: 12px; }
  .ios-card__header { background: #6e5ad9 !important; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
}
</style>

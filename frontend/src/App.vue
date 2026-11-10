<template>
  <div class="app-shell">
    <header class="nav-bar">
      <div class="nav-bar__inner">
        <RouterLink class="nav-brand" to="/">
          <span class="nav-brand__logo">🧭</span>
          <span>智旅云图</span>
        </RouterLink>
        <nav class="nav-tabs">
          <RouterLink to="/" class="nav-tab" active-class="nav-tab--active" exact-active-class="nav-tab--active">规划</RouterLink>
          <RouterLink to="/history" class="nav-tab" active-class="nav-tab--active">历史</RouterLink>
        </nav>
      </div>
    </header>
    <main class="page-content">
      <RouterView />
    </main>
    <footer class="app-footer">
      LLM 负责偏好 · CP-SAT 负责可行性 · 多城市覆盖 · 评测可复现
    </footer>
  </div>
</template>

<script setup lang="ts"></script>

<style>
:root {
  --ios-blue: #007aff;
  --ios-red: #ff3b30;
  --ios-green: #34c759;
  --ios-orange: #ff9500;
  --ios-bg: #f2f2f7;
  --ios-card: #ffffff;
  --ios-text: #1c1c1e;
  --ios-subtext: #8e8e93;
  --ios-border: rgba(0, 0, 0, 0.06);
}
* { box-sizing: border-box; }
body {
  margin: 0;
  min-width: 320px;
  font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", "PingFang SC", "Microsoft YaHei", sans-serif;
  background: var(--ios-bg);
  color: var(--ios-text);
  -webkit-font-smoothing: antialiased;
}
a { color: var(--ios-blue); text-decoration: none; }

.app-shell { min-height: 100vh; padding-top: 56px; display: flex; flex-direction: column; }
.nav-bar {
  position: fixed; top: 0; left: 0; right: 0; z-index: 100;
  background: rgba(255, 255, 255, 0.78);
  backdrop-filter: saturate(180%) blur(20px);
  -webkit-backdrop-filter: saturate(180%) blur(20px);
  border-bottom: 0.5px solid rgba(0, 0, 0, 0.1);
}
.nav-bar__inner {
  max-width: 1280px; margin: 0 auto; height: 56px; padding: 0 20px;
  display: flex; align-items: center; justify-content: space-between;
}
.nav-brand { display: flex; align-items: center; gap: 8px; font-size: 17px; font-weight: 700; color: var(--ios-text); }
.nav-brand__logo { font-size: 20px; }
.nav-tabs { display: flex; gap: 2px; padding: 3px; border-radius: 10px; background: rgba(0, 0, 0, 0.04); }
.nav-tab { padding: 6px 16px; border-radius: 8px; font-size: 13px; font-weight: 500; color: var(--ios-subtext); }
.nav-tab--active { background: #fff; color: var(--ios-text); box-shadow: 0 1px 3px rgba(0, 0, 0, 0.08); }
.page-content { flex: 1; width: 100%; max-width: 1280px; margin: 0 auto; padding: 20px 20px 40px; }
.app-footer { text-align: center; font-size: 12px; color: var(--ios-subtext); padding: 24px 0 32px; }

/* 通用 iOS 组件 */
.ios-card { padding: 20px; border-radius: 12px; background: var(--ios-card); box-shadow: 0 1px 3px rgba(0, 0, 0, 0.08); }
.ios-card__header {
  display: flex; align-items: center; justify-content: space-between; gap: 8px;
  font-size: 15px; font-weight: 600; margin-bottom: 14px; padding-bottom: 10px;
  border-bottom: 0.5px solid var(--ios-border);
}
.ios-label { font-size: 13px; font-weight: 500; color: var(--ios-subtext); display: block; margin-bottom: 6px; }
.ios-input, .ios-select, .ios-textarea {
  width: 100%; padding: 8px 12px; border: 1px solid #d1d1d6; border-radius: 8px;
  background: #fff; font-size: 15px; color: var(--ios-text); outline: none; font-family: inherit;
}
.ios-input, .ios-select { height: 36px; }
.ios-input:focus, .ios-select:focus, .ios-textarea:focus { border-color: var(--ios-blue); }
.ios-textarea { resize: vertical; }
.ios-btn {
  border: none; border-radius: 8px; padding: 8px 14px; font-size: 14px; font-weight: 500;
  cursor: pointer; transition: all 0.15s ease; font-family: inherit;
}
.ios-btn:active { transform: scale(0.97); }
.ios-btn:disabled { opacity: 0.45; cursor: not-allowed; }
.ios-btn--primary { background: var(--ios-blue); color: #fff; }
.ios-btn--ghost { background: #f2f2f7; color: var(--ios-text); }
.ios-btn--danger { background: var(--ios-red); color: #fff; }
.ios-btn--sm { padding: 6px 12px; font-size: 13px; }
.ios-chips { display: flex; flex-wrap: wrap; gap: 8px; }
.ios-chip {
  border: 1px solid #d1d1d6; border-radius: 20px; padding: 6px 14px; background: #fff;
  font-size: 13px; color: var(--ios-text); cursor: pointer; transition: all 0.15s ease;
}
.ios-chip:active { transform: scale(0.97); }
.ios-chip--active { border-color: var(--ios-blue); background: var(--ios-blue); color: #fff; }
.ios-muted { color: var(--ios-subtext); font-size: 13px; }
.status-pill { display: inline-flex; align-items: center; gap: 4px; padding: 3px 10px; border-radius: 999px; font-size: 12px; font-weight: 600; background: #e5e7eb; }
.status-pill--success { background: #d1fae5; color: #065f46; }
.status-pill--partial { background: #fef3c7; color: #92400e; }
.status-pill--error { background: #fee2e2; color: #991b1b; }
.error-text { color: var(--ios-red); font-size: 13px; margin: 8px 0 0; }

@media (max-width: 768px) {
  .app-shell { padding-top: 52px; }
  .nav-bar__inner { height: 52px; padding: 0 16px; }
  .page-content { padding: 16px 16px 32px; }
}
</style>

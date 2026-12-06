<template>
  <div class="app-shell">
    <header class="site-header">
      <div class="site-header__inner">
        <RouterLink to="/" class="brand">
          <span class="brand__mark" aria-hidden="true">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none">
              <path
                d="M12 2L15.2 8.8L22 12L15.2 15.2L12 22L8.8 15.2L2 12L8.8 8.8L12 2Z"
                fill="currentColor"
              />
            </svg>
          </span>
          <span class="brand__name">智旅云图</span>
          <span class="brand__tag">Trip Agent</span>
        </RouterLink>

        <nav class="site-nav" aria-label="主导航">
          <RouterLink to="/" class="site-nav__link" exact-active-class="site-nav__link--active">规划</RouterLink>
          <a
            :href="resultLink"
            :class="[
              'site-nav__link',
              { 'site-nav__link--disabled': !lastTripId, 'site-nav__link--active': isResult },
            ]"
            @click.prevent="goResult"
          >
            结果
          </a>
          <RouterLink to="/history" class="site-nav__link" active-class="site-nav__link--active">历史</RouterLink>
        </nav>

        <div class="site-actions">
          <button
            type="button"
            class="theme-toggle"
            :title="theme === 'dark' ? '切换到浅色极简模式' : '切换到深空氛围模式'"
            @click="toggleTheme"
          >
            <svg v-if="theme === 'dark'" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <circle cx="12" cy="12" r="4" />
              <path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41" />
            </svg>
            <svg v-else width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z" />
            </svg>
            <span class="theme-toggle__label">{{ theme === 'dark' ? '浅色' : '深空' }}</span>
          </button>

          <RouterLink v-if="!isHome" to="/" class="ios-btn ios-btn--primary ios-btn--sm nav-cta">新建规划</RouterLink>
          <RouterLink v-else to="/history" class="ios-btn ios-btn--secondary ios-btn--sm nav-cta">历史行程</RouterLink>
        </div>
      </div>
    </header>

    <main class="page-content">
      <RouterView />
    </main>

    <div class="footer-aurora" aria-hidden="true"></div>
    <footer class="site-footer">
      <div class="site-footer__inner">
        <div class="footer-brand">
          <div class="footer-brand__row">
            <span class="footer-brand__mark" aria-hidden="true">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none">
                <path d="M12 2L15.2 8.8L22 12L15.2 15.2L12 22L8.8 15.2L2 12L8.8 8.8L12 2Z" fill="currentColor" />
              </svg>
            </span>
            <strong>智旅云图 · Trip Agent</strong>
          </div>
          <p class="footer-brand__desc">
            面向复杂旅行约束的 Neuro-Symbolic 行程规划工作台，结合大语言模型、混合 RAG 与 CP-SAT 求解器输出可执行行程。
          </p>
        </div>

        <div class="footer-col">
          <h4>核心引擎</h4>
          <span>智能协同（Agent + CP-SAT）</span>
          <span>快速规划（CP-SAT 运筹求解）</span>
          <span>多轮局部锁定与版本 Diff</span>
        </div>

        <div class="footer-col">
          <h4>页面导航</h4>
          <RouterLink to="/">行程规划</RouterLink>
          <RouterLink to="/history">历史行程</RouterLink>
          <a v-if="lastTripId" :href="resultLink" @click.prevent="goResult">最近一次结果</a>
        </div>

        <div class="footer-col">
          <h4>使用说明</h4>
          <span>行程与费用由 AI 及数据模型估算，开放时间、余票与房态请以实际预订信息为准。</span>
        </div>
      </div>
      <div class="site-footer__bottom">
        <span>© {{ currentYear }} 智旅云图 Trip Agent</span>
        <span>支持浅色极简 / 深空氛围双主题 · 规范见 design.md</span>
      </div>
    </footer>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useTheme } from './composables/useTheme'

const route = useRoute()
const router = useRouter()
const { theme, toggleTheme } = useTheme()
const lastTripId = ref('')
const currentYear = new Date().getFullYear()

const resultLink = computed(() => (lastTripId.value ? `/result/${lastTripId.value}` : '#'))
const isResult = computed(() => route.path.startsWith('/result'))
const isHome = computed(() => route.path === '/')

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

<style scoped>
.app-shell {
  min-height: 100vh;
  display: flex;
  flex-direction: column;
  background: var(--bg-canvas);
  color: var(--text-primary);
}

/* ==========================================================================
   Sticky Minimalist Navigation Bar (64px)
   ========================================================================== */
.site-header {
  position: sticky;
  top: 0;
  z-index: 100;
  height: 64px;
  background: var(--bg-nav);
  backdrop-filter: blur(18px);
  -webkit-backdrop-filter: blur(18px);
  border-bottom: 1px solid var(--border-subtle);
  transition: background-color 0.22s ease, border-color 0.22s ease;
}

.site-header__inner {
  width: 100%;
  max-width: 1240px;
  height: 100%;
  margin: 0 auto;
  padding: 0 24px;
  display: grid;
  grid-template-columns: 1fr auto 1fr;
  align-items: center;
  gap: 16px;
}

.brand {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  color: var(--text-primary);
  justify-self: start;
}

.brand:hover {
  opacity: 1;
}

.brand__mark {
  width: 28px;
  height: 28px;
  border-radius: 8px;
  background: var(--color-primary);
  color: var(--color-on-primary);
  display: grid;
  place-items: center;
  flex-shrink: 0;
  transition: background-color 0.2s ease, color 0.2s ease;
}

.brand__name {
  font-size: 15px;
  font-weight: 700;
  letter-spacing: -0.015em;
  color: var(--text-primary);
}

.brand__tag {
  font-size: 11px;
  font-weight: 600;
  color: var(--text-muted);
  padding: 2px 7px;
  border-radius: 999px;
  border: 1px solid var(--border-default);
  letter-spacing: 0.02em;
}

.site-nav {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  justify-self: center;
}

.site-nav__link {
  position: relative;
  padding: 7px 16px;
  border-radius: 999px;
  font-size: 14px;
  font-weight: 500;
  color: var(--text-secondary);
  transition: color 0.16s ease, background-color 0.16s ease;
  cursor: pointer;
}

.site-nav__link:hover:not(.site-nav__link--disabled) {
  color: var(--text-primary);
  background: var(--bg-subtle);
  opacity: 1;
}

.site-nav__link--active {
  color: var(--text-primary);
  background: var(--bg-subtle);
  font-weight: 600;
}

.site-nav__link--disabled {
  opacity: 0.48;
  cursor: not-allowed;
}

.site-actions {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  justify-self: end;
}

.theme-toggle {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 32px;
  padding: 0 12px;
  border-radius: 999px;
  border: 1px solid var(--border-default);
  background: var(--bg-surface);
  color: var(--text-secondary);
  font-size: 12px;
  font-weight: 500;
  font-family: inherit;
  cursor: pointer;
  transition: all 0.18s ease;
}

.theme-toggle:hover {
  color: var(--text-primary);
  border-color: var(--border-strong);
  background: var(--bg-surface-hover);
}

.nav-cta {
  font-size: 13px;
}

/* ==========================================================================
   Main Page Shell
   ========================================================================== */
.page-content {
  flex: 1;
  width: 100%;
  max-width: 1240px;
  margin: 0 auto;
  padding: 28px 24px 72px;
  position: relative;
  z-index: 1;
}

/* ==========================================================================
   Dark-mode Horizon Aurora & Editorial Footer (Light: #18181B, Dark: #0E0E11)
   ========================================================================== */
.footer-aurora {
  height: 0;
  pointer-events: none;
  background: var(--grad-aurora);
  transition: height 0.3s ease;
}

:global([data-theme="dark"]) .footer-aurora {
  height: 110px;
  margin-top: -36px;
}

.site-footer {
  background: var(--bg-footer);
  color: var(--text-inverse);
  border-top: 1px solid rgba(255, 255, 255, 0.08);
}

.site-footer__inner {
  width: 100%;
  max-width: 1240px;
  margin: 0 auto;
  padding: 52px 24px 36px;
  display: grid;
  grid-template-columns: 1.8fr 1fr 0.8fr 1.2fr;
  gap: 32px;
}

.footer-brand__row {
  display: flex;
  align-items: center;
  gap: 9px;
  font-size: 15px;
  margin-bottom: 12px;
}

.footer-brand__mark {
  width: 24px;
  height: 24px;
  border-radius: 6px;
  background: rgba(255, 255, 255, 0.14);
  color: #ffffff;
  display: grid;
  place-items: center;
}

.footer-brand__desc {
  margin: 0;
  max-width: 340px;
  font-size: 13px;
  line-height: 1.7;
  color: var(--text-inverse-muted);
}

.footer-col {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.footer-col h4 {
  margin: 0 0 4px;
  font-size: 12px;
  font-weight: 600;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: rgba(255, 255, 255, 0.92);
}

.footer-col span,
.footer-col a {
  font-size: 13px;
  line-height: 1.6;
  color: var(--text-inverse-muted);
}

.footer-col a:hover {
  color: #ffffff;
  opacity: 1;
}

.site-footer__bottom {
  width: 100%;
  max-width: 1240px;
  margin: 0 auto;
  padding: 16px 24px 24px;
  border-top: 1px solid rgba(255, 255, 255, 0.08);
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  font-size: 12px;
  color: rgba(255, 255, 255, 0.48);
}

@media (max-width: 900px) {
  .site-footer__inner {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 768px) {
  .site-header__inner {
    padding: 0 16px;
    grid-template-columns: auto 1fr auto;
    gap: 8px;
  }

  .brand__tag,
  .nav-cta {
    display: none;
  }

  .site-nav__link {
    padding: 6px 12px;
    font-size: 13px;
  }

  .theme-toggle__label {
    display: none;
  }

  .theme-toggle {
    padding: 0 9px;
  }

  .page-content {
    padding: 20px 16px 52px;
  }

  .site-footer__inner {
    grid-template-columns: 1fr;
    padding: 36px 16px 24px;
    gap: 24px;
  }

  .site-footer__bottom {
    padding: 14px 16px 20px;
  }
}
</style>

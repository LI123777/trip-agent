<template>
  <aside class="side-nav">
    <div class="side-nav__card">
      <div class="side-nav__head">
        <span class="eyebrow">Navigation</span>
        <div class="side-nav__title">行程目录</div>
      </div>

      <nav class="side-links" aria-label="行程目录">
        <a v-for="(item, idx) in sections" :key="item.id" :href="'#' + item.id" class="side-link">
          <span class="side-link__num tabular-nums">{{ String(idx + 1).padStart(2, '0') }}</span>
          <span>{{ item.label }}</span>
        </a>
      </nav>

      <div class="side-actions">
        <RouterLink to="/" class="ios-btn ios-btn--primary ios-btn--sm side-btn">返回规划页</RouterLink>
        <button type="button" class="ios-btn ios-btn--ghost ios-btn--sm side-btn" @click="emit('save')">保存行程</button>
        <RouterLink to="/history" class="ios-btn ios-btn--ghost ios-btn--sm side-btn">历史列表</RouterLink>
        <div class="side-export-row">
          <button type="button" class="ios-btn ios-btn--ghost ios-btn--sm side-btn" @click="emit('pdf')">导出 PDF</button>
          <a :href="exportUrl" class="ios-btn ios-btn--ghost ios-btn--sm side-btn" target="_blank">导出 MD</a>
        </div>
      </div>

      <p v-if="savedMessage" class="side-saved">{{ savedMessage }}</p>
    </div>
  </aside>
</template>

<script setup lang="ts">
import { computed } from 'vue'

const props = defineProps<{ tripId: number | string; savedMessage?: string; showAgent?: boolean }>()
const emit = defineEmits<{ save: []; pdf: [] }>()

const baseSections = [
  { id: 'overview', label: '行程概览' },
  { id: 'budget', label: '预算明细' },
  { id: 'map', label: '景点地图' },
  { id: 'weather', label: '天气信息' },
]
const sections = computed(() => [
  ...baseSections,
  ...(props.showAgent ? [{ id: 'agent', label: 'Agent 过程' }] : []),
  { id: 'adjust', label: '智能调整' },
  { id: 'cost', label: '每天花费' },
  { id: 'highlights', label: '重点景点' },
  { id: 'days', label: '每日行程' },
])

const exportUrl = computed(() => `/api/trip/${props.tripId}/export.md`)
</script>

<style scoped>
.side-nav {
  position: sticky;
  top: 84px;
}

.side-nav__card {
  background: var(--bg-surface);
  border: 1px solid var(--border-default);
  border-radius: var(--radius-card);
  padding: 16px;
  box-shadow: var(--shadow-card);
}

.side-nav__head {
  padding-bottom: 12px;
  margin-bottom: 10px;
  border-bottom: 1px solid var(--border-subtle);
}

.side-nav__title {
  margin-top: 2px;
  font-size: 14px;
  font-weight: 600;
  color: var(--text-primary);
}

.side-links {
  display: grid;
  gap: 2px;
}

.side-link {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 10px;
  border-radius: 9px;
  color: var(--text-secondary);
  font-size: 13px;
  font-weight: 500;
  transition: background-color 0.15s ease, color 0.15s ease;
}

.side-link:hover {
  background: var(--bg-subtle);
  color: var(--text-primary);
  opacity: 1;
}

.side-link__num {
  font-family: var(--font-mono);
  font-size: 11px;
  color: var(--text-muted);
}

.side-actions {
  display: grid;
  gap: 8px;
  margin-top: 14px;
  padding-top: 14px;
  border-top: 1px solid var(--border-subtle);
}

.side-btn {
  width: 100%;
}

.side-export-row {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}

.side-saved {
  margin: 10px 2px 0;
  font-size: 12px;
  color: var(--status-success-text);
  text-align: center;
}

@media (max-width: 1080px) {
  .side-nav {
    position: static;
  }

  .side-links {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
  }

  .side-link {
    background: var(--bg-subtle);
    padding: 6px 12px;
  }

  .side-actions {
    grid-template-columns: repeat(auto-fit, minmax(110px, 1fr));
  }

  .side-export-row {
    grid-column: span 2;
  }
}
</style>

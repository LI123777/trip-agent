<template>
  <aside class="side-nav">
    <div class="side-nav__card">
      <div class="side-nav__title">行程导航</div>
      <a v-for="item in sections" :key="item.id" :href="'#' + item.id" class="side-link">
        <span class="side-link__icon">{{ item.icon }}</span>
        <span>{{ item.label }}</span>
      </a>
      <div class="side-actions">
        <RouterLink to="/" class="side-btn side-btn--primary">返回规划页</RouterLink>
        <button class="side-btn side-btn--light" @click="emit('save')">保存行程</button>
        <RouterLink to="/history" class="side-btn side-btn--light">历史列表</RouterLink>
        <button class="side-btn side-btn--mint" @click="emit('pdf')">导出 PDF</button>
        <a :href="exportUrl" class="side-btn side-btn--mint" target="_blank">导出 Markdown</a>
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
  { id: 'overview', icon: '🧭', label: '行程概览' },
  { id: 'budget', icon: '💰', label: '预算明细' },
  { id: 'map', icon: '🗺️', label: '景点地图' },
  { id: 'weather', icon: '☀️', label: '天气信息' },
]
const sections = computed(() => [
  ...baseSections,
  ...(props.showAgent ? [{ id: 'agent', icon: '🧠', label: 'Agent 过程' }] : []),
  { id: 'adjust', icon: '🧩', label: '智能调整' },
  { id: 'cost', icon: '📊', label: '每天花费' },
  { id: 'highlights', icon: '🏞️', label: '重点景点' },
  { id: 'days', icon: '📅', label: '每日行程' },
])

const exportUrl = computed(() => `/api/trip/${props.tripId}/export.md`)
</script>

<style scoped>
.side-nav { position: sticky; top: 16px; }
.side-nav__card { background: #fff; border-radius: 16px; padding: 10px; box-shadow: 0 8px 24px rgba(98, 79, 182, 0.10); }
.side-nav__title {
  background: linear-gradient(135deg, #8f7ee9, #7763d9); color: #fff; border-radius: 10px;
  padding: 9px 14px; font-size: 14px; font-weight: 600; margin-bottom: 8px;
}
.side-link {
  display: flex; align-items: center; gap: 8px; padding: 8px 12px; border-radius: 8px;
  color: #5f5878; font-size: 13px; transition: background 0.15s ease;
}
.side-link:hover { background: #f4f0ff; color: var(--violet-700); }
.side-link__icon { font-size: 13px; width: 18px; text-align: center; }
.side-actions { display: grid; gap: 6px; margin-top: 10px; padding-top: 10px; border-top: 1px solid #f0ecff; }
.side-btn {
  display: block; text-align: center; border: none; border-radius: 9px; padding: 8px 10px;
  font-size: 13px; cursor: pointer; font-family: inherit;
}
.side-btn--primary { background: linear-gradient(135deg, #8a77e8, #6e5ad9); color: #fff; }
.side-btn--light { background: #f3efff; color: var(--violet-700); }
.side-btn--mint { background: #e4f7ee; color: #1d8a5a; }
.side-saved { margin: 8px 2px 2px; font-size: 11px; color: #2fae78; text-align: center; }
@media (max-width: 980px) {
  .side-nav { position: static; }
  .side-nav__card { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
  .side-nav__title { flex: 1 0 100%; }
  .side-link { flex: 0 0 auto; }
  .side-actions { flex: 1 0 100%; grid-template-columns: repeat(auto-fit, minmax(100px, 1fr)); display: grid; margin-top: 4px; padding-top: 8px; }
}
</style>

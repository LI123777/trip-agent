<template>
  <section class="history-page">
    <!-- Editorial Page Header -->
    <header class="history-hero">
      <div class="history-hero__left">
        <span class="eyebrow">Saved Itineraries</span>
        <h1 class="history-hero__title">历史行程记录</h1>
        <p class="history-hero__sub">随时回看已生成方案、对比修订版本或清理不再需要的行程。</p>
      </div>
      <div class="history-hero__actions">
        <button type="button" class="ios-btn ios-btn--ghost ios-btn--sm" :disabled="loading" @click="load">
          {{ loading ? '加载中…' : '刷新列表' }}
        </button>
        <RouterLink class="ios-btn ios-btn--primary ios-btn--sm" to="/">新建行程</RouterLink>
      </div>
    </header>

    <!-- Summary Metrics -->
    <div v-if="!loading && items.length" class="stats-row">
      <div class="stat-tile">
        <span>已保存行程</span>
        <strong class="tabular-nums">{{ items.length }}</strong>
      </div>
      <div class="stat-tile">
        <span>覆盖城市</span>
        <strong class="tabular-nums">{{ uniqueCityCount }}</strong>
      </div>
      <div class="stat-tile">
        <span>完全可行方案</span>
        <strong class="tabular-nums">{{ successCount }}</strong>
      </div>
    </div>

    <!-- Batch Management Toolbar -->
    <div v-if="items.length" class="ios-card toolbar-card">
      <div class="history-toolbar">
        <label class="select-all">
          <input
            type="checkbox"
            :checked="allSelected"
            :indeterminate="selectedCount > 0 && !allSelected"
            @change="toggleAll"
          />
          <span>全选</span>
        </label>
        <span class="ios-muted tabular-nums">已选 {{ selectedCount }} / {{ items.length }} 条</span>
        <div class="toolbar-actions">
          <button
            v-if="selectedCount"
            type="button"
            class="ios-btn ios-btn--ghost ios-btn--sm"
            :disabled="batchDeleting"
            @click="clearSelection"
          >
            取消选择
          </button>
          <button
            type="button"
            class="ios-btn ios-btn--danger ios-btn--sm"
            :disabled="!selectedCount || batchDeleting"
            @click="batchRemove"
          >
            {{ batchDeleting ? '批量删除中…' : `批量删除${selectedCount ? `（${selectedCount}）` : ''}` }}
          </button>
        </div>
      </div>
      <p v-if="error" class="error-text">{{ error }}</p>
    </div>

    <div v-if="loading" class="ios-card ios-empty">正在加载历史行程…</div>
    <div v-else-if="items.length === 0" class="ios-card ios-empty">
      <template v-if="error">
        <p class="empty-title">历史行程加载失败</p>
        <p class="error-text" style="margin: 0">{{ error }}</p>
        <button type="button" class="ios-btn ios-btn--primary" @click="load">重试加载</button>
      </template>
      <template v-else>
        <p class="empty-title">还没有保存过的行程</p>
        <p class="ios-muted">选定目的地与预算，几秒即可生成一份可执行的旅行方案。</p>
        <RouterLink class="ios-btn ios-btn--primary" to="/">去规划第一条行程</RouterLink>
      </template>
    </div>

    <div v-else class="history-grid">
      <article
        v-for="item in items"
        :key="item.id"
        :class="['ios-card', 'history-card', { 'history-card--selected': isSelected(item.id) }]"
      >
        <div class="history-card__head">
          <label class="card-check" :title="`选择行程 #${item.id}`">
            <input type="checkbox" :checked="isSelected(item.id)" @change="toggleSelect(item.id)" />
          </label>
          <span class="history-card__city">{{ item.city }}</span>
          <span :class="['status-pill', statusClass(item.status)]">{{ statusLabel(item.status) }}</span>
        </div>

        <div class="history-card__meta tabular-nums">
          <span>行程 #{{ item.id }}</span>
          <span>·</span>
          <span>{{ item.days }} 天</span>
        </div>
        <div class="history-card__time tabular-nums">{{ formatTime(item.created_at) }}</div>

        <div class="history-card__actions">
          <RouterLink class="ios-btn ios-btn--primary ios-btn--sm" :to="`/result/${item.id}`">查看详情</RouterLink>
          <button
            type="button"
            class="ios-btn ios-btn--danger ios-btn--sm"
            :disabled="deletingId === item.id"
            @click="remove(item.id)"
          >
            {{ deletingId === item.id ? '删除中…' : '删除' }}
          </button>
        </div>
      </article>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { deleteTrip, deleteTrips, listTrips } from '../api/history'
import { toApiError } from '../api/client'
import type { TripSummary } from '../types'

const items = ref<TripSummary[]>([])
const loading = ref(true)
const deletingId = ref<number | null>(null)
const selectedIds = ref<number[]>([])
const batchDeleting = ref(false)
const error = ref('')

const selectedCount = computed(() => selectedIds.value.length)
const allSelected = computed(() => items.value.length > 0 && selectedIds.value.length === items.value.length)
const uniqueCityCount = computed(() => new Set(items.value.map((item) => item.city).filter(Boolean)).size)
const successCount = computed(() => items.value.filter((item) => item.status === 'success').length)

function statusClass(status: string): string {
  if (status === 'success') return 'status-pill--success'
  if (status === 'partial') return 'status-pill--partial'
  return 'status-pill--error'
}

function statusLabel(status: string): string {
  const labels: Record<string, string> = {
    success: '可行',
    partial: '部分可行',
    honest_fail: '无法满足',
    error: '失败',
  }
  return labels[status] ?? status
}

function formatTime(value?: string): string {
  if (!value) return '未记录'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString()
}

function isSelected(id: number): boolean {
  return selectedIds.value.includes(id)
}

function toggleSelect(id: number) {
  if (isSelected(id)) selectedIds.value = selectedIds.value.filter((item) => item !== id)
  else selectedIds.value = [...selectedIds.value, id]
}

function toggleAll(event: Event) {
  const checked = (event.target as HTMLInputElement).checked
  selectedIds.value = checked ? items.value.map((item) => item.id) : []
}

function clearSelection() {
  selectedIds.value = []
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    items.value = await listTrips()
    selectedIds.value = []
  } catch (err) {
    error.value = toApiError(err).message
  } finally {
    loading.value = false
  }
}

async function remove(id: number) {
  if (!window.confirm('确定删除这条历史行程吗？')) return
  deletingId.value = id
  error.value = ''
  try {
    await deleteTrip(id)
    items.value = items.value.filter((item) => item.id !== id)
    selectedIds.value = selectedIds.value.filter((item) => item !== id)
  } catch (err) {
    error.value = toApiError(err).message
  } finally {
    deletingId.value = null
  }
}

async function batchRemove() {
  if (!selectedIds.value.length) return
  const ids = [...selectedIds.value]
  if (!window.confirm(`确定删除选中的 ${ids.length} 条历史行程吗？删除后不可恢复。`)) return
  batchDeleting.value = true
  error.value = ''
  try {
    const result = await deleteTrips(ids)
    const deleted = new Set(ids)
    items.value = items.value.filter((item) => !deleted.has(item.id))
    selectedIds.value = []
    if (result.not_found?.length) {
      error.value = `有 ${result.not_found.length} 条行程已不存在，列表已刷新`
      await load()
    }
  } catch (err) {
    error.value = toApiError(err).message
  } finally {
    batchDeleting.value = false
  }
}

onMounted(load)
</script>

<style scoped>
.history-page {
  display: grid;
  gap: 24px;
  max-width: 1120px;
  margin: 0 auto;
}

.history-hero {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 20px;
  padding: 16px 0 24px;
  border-bottom: 1px solid var(--border-subtle);
  flex-wrap: wrap;
}

.history-hero__title {
  margin: 8px 0 8px;
  font-family: var(--font-display);
  font-size: var(--text-h1);
  font-weight: var(--display-weight);
  line-height: 1.18;
  letter-spacing: var(--display-tracking);
  color: var(--text-primary);
}

.history-hero__sub {
  margin: 0;
  font-size: 14px;
  color: var(--text-secondary);
}

.history-hero__actions {
  display: flex;
  gap: 10px;
}

.stats-row {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 16px;
}

.stat-tile {
  padding: 18px 20px;
  border-radius: var(--radius-card);
  background: var(--bg-subtle);
  border: 1px solid var(--border-subtle);
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.stat-tile span {
  font-size: 12px;
  color: var(--text-muted);
}

.stat-tile strong {
  font-size: 26px;
  font-weight: 700;
  color: var(--text-primary);
  line-height: 1.2;
}

.toolbar-card {
  padding: 14px 20px;
}

.history-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
}

.select-all {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  font-weight: 500;
  color: var(--text-primary);
  cursor: pointer;
}

.select-all input,
.card-check input {
  accent-color: var(--color-accent);
  width: 16px;
  height: 16px;
  cursor: pointer;
}

.toolbar-actions {
  display: flex;
  gap: 8px;
  margin-left: auto;
}

.ios-empty {
  text-align: center;
  padding: 56px 24px;
  display: grid;
  gap: 12px;
  justify-items: center;
}

.empty-title {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  color: var(--text-primary);
}

.history-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(290px, 1fr));
  gap: 20px;
}

.history-card {
  display: flex;
  flex-direction: column;
  gap: 10px;
  transition: border-color 0.18s ease, box-shadow 0.18s ease, transform 0.18s ease;
}

.history-card:hover {
  border-color: var(--border-strong);
  box-shadow: var(--shadow-card-hover);
  transform: translateY(-2px);
}

.history-card--selected {
  border-color: var(--color-accent);
  box-shadow: var(--focus-ring), var(--shadow-card-hover);
}

.history-card__head {
  display: flex;
  align-items: center;
  gap: 10px;
}

.history-card__city {
  font-size: 20px;
  font-weight: 700;
  color: var(--text-primary);
  letter-spacing: -0.015em;
  flex: 1;
}

.history-card__meta {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  font-weight: 500;
  color: var(--text-secondary);
}

.history-card__time {
  font-size: 12px;
  color: var(--text-muted);
}

.history-card__actions {
  display: flex;
  gap: 8px;
  margin-top: auto;
  padding-top: 14px;
  border-top: 1px solid var(--border-subtle);
}

.card-check {
  display: inline-flex;
}

@media (max-width: 640px) {
  .stats-row {
    grid-template-columns: 1fr;
  }

  .toolbar-actions {
    width: 100%;
    margin-left: 0;
  }

  .toolbar-actions .ios-btn {
    flex: 1;
  }
}
</style>

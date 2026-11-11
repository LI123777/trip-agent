<template>
  <section class="history-page">
    <div class="ios-card">
      <div class="ios-card__header">
        <span>📚 历史行程</span>
        <button class="ios-btn ios-btn--ghost ios-btn--sm" :disabled="loading" @click="load">{{ loading ? '加载中...' : '刷新' }}</button>
      </div>
      <p class="ios-muted" style="margin: 0">你保存过的行程</p>

      <div v-if="items.length" class="history-toolbar">
        <label class="select-all">
          <input
            type="checkbox"
            :checked="allSelected"
            :indeterminate="selectedCount > 0 && !allSelected"
            @change="toggleAll"
          />
          <span>全选</span>
        </label>
        <span class="ios-muted">已选 {{ selectedCount }} / {{ items.length }} 条</span>
        <div class="toolbar-actions">
          <button v-if="selectedCount" class="ios-btn ios-btn--ghost ios-btn--sm" :disabled="batchDeleting" @click="clearSelection">取消选择</button>
          <button class="ios-btn ios-btn--danger ios-btn--sm" :disabled="!selectedCount || batchDeleting" @click="batchRemove">
            {{ batchDeleting ? '批量删除中...' : `批量删除${selectedCount ? `（${selectedCount}）` : ''}` }}
          </button>
        </div>
      </div>
      <p v-if="error" class="error-text" style="margin: 8px 0 0">{{ error }}</p>
    </div>

    <div v-if="loading" class="ios-card ios-empty">正在加载...</div>
    <div v-else-if="items.length === 0" class="ios-card ios-empty">
      <p>还没有历史行程</p>
      <RouterLink class="ios-btn ios-btn--primary" to="/">去规划一条</RouterLink>
    </div>
    <div v-else class="history-grid">
      <div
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
        <div class="ios-muted">{{ item.days }} 天行程</div>
        <div class="ios-muted">生成时间：{{ formatTime(item.created_at) }}</div>
        <div class="history-card__actions">
          <RouterLink class="ios-btn ios-btn--primary ios-btn--sm" :to="`/result/${item.id}`">查看详情</RouterLink>
          <button class="ios-btn ios-btn--danger ios-btn--sm" :disabled="deletingId === item.id" @click="remove(item.id)">
            {{ deletingId === item.id ? '删除中...' : '删除' }}
          </button>
        </div>
      </div>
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
.history-page { display: grid; gap: 12px; max-width: 1080px; margin: 0 auto; }
.ios-empty { text-align: center; padding: 48px 20px; display: grid; gap: 14px; justify-items: center; }
.history-toolbar {
  display: flex; flex-wrap: wrap; align-items: center; gap: 10px;
  margin-top: 12px; padding-top: 12px; border-top: 1px dashed #efeaff;
}
.select-all { display: inline-flex; align-items: center; gap: 6px; font-size: 13px; color: #4b4563; cursor: pointer; }
.select-all input, .card-check input { accent-color: var(--violet-600, #6e5ad9); width: 16px; height: 16px; cursor: pointer; }
.toolbar-actions { display: flex; gap: 8px; margin-left: auto; }
.history-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 12px; }
.history-card { display: flex; flex-direction: column; gap: 8px; transition: box-shadow 0.15s ease, border-color 0.15s ease; }
.history-card--selected { border: 1.5px solid #8f7ee9; box-shadow: 0 8px 24px rgba(110, 90, 217, 0.16); }
.history-card__head { display: flex; align-items: center; gap: 8px; }
.history-card__city { font-size: 20px; font-weight: 700; flex: 1; }
.history-card__actions { display: flex; gap: 8px; margin-top: auto; padding-top: 12px; border-top: 0.5px solid var(--ios-border); }
.card-check { display: inline-flex; }
@media (max-width: 640px) {
  .toolbar-actions { width: 100%; margin-left: 0; }
  .toolbar-actions .ios-btn { flex: 1; }
}
</style>

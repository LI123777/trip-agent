<template>
  <section class="history-page">
    <div class="ios-card">
      <div class="ios-card__header">
        <span>📚 历史行程</span>
        <button class="ios-btn ios-btn--ghost ios-btn--sm" :disabled="loading" @click="load">{{ loading ? '加载中...' : '刷新' }}</button>
      </div>
      <p class="ios-muted" style="margin: 0">已保存到 SQLite 的行程记录</p>
    </div>

    <div v-if="loading" class="ios-card ios-empty">正在加载...</div>
    <div v-else-if="items.length === 0" class="ios-card ios-empty">
      <p>还没有历史行程</p>
      <RouterLink class="ios-btn ios-btn--primary" to="/">去规划一条</RouterLink>
    </div>
    <div v-else class="history-grid">
      <div v-for="item in items" :key="item.id" class="ios-card history-card">
        <div class="history-card__head">
          <span class="history-card__city">{{ item.city }}</span>
          <span :class="['status-pill', statusClass(item.status)]">{{ item.status }}</span>
        </div>
        <div class="ios-muted">{{ item.days }} 天 · 成本 ¥{{ item.cost_cny.toFixed(4) }}</div>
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
import { onMounted, ref } from 'vue'
import { deleteTrip, listTrips } from '../api/history'
import { toApiError } from '../api/client'
import type { TripSummary } from '../types'

const items = ref<TripSummary[]>([])
const loading = ref(true)
const deletingId = ref<number | null>(null)

function statusClass(status: string): string {
  if (status === 'success') return 'status-pill--success'
  if (status === 'partial') return 'status-pill--partial'
  return 'status-pill--error'
}

function formatTime(value?: string): string {
  if (!value) return '未记录'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString()
}

async function load() {
  loading.value = true
  try {
    items.value = await listTrips()
  } catch (err) {
    console.error(toApiError(err))
  } finally {
    loading.value = false
  }
}

async function remove(id: number) {
  if (!window.confirm('确定删除这条历史行程吗？')) return
  deletingId.value = id
  try {
    await deleteTrip(id)
    items.value = items.value.filter((item) => item.id !== id)
  } catch (err) {
    console.error(toApiError(err))
  } finally {
    deletingId.value = null
  }
}

onMounted(load)
</script>

<style scoped>
.history-page { display: grid; gap: 12px; max-width: 1080px; margin: 0 auto; }
.history-header { display: flex; justify-content: space-between; align-items: center; gap: 12px; }
.history-title { margin: 0 0 4px; font-size: 22px; font-weight: 700; }
.ios-empty { text-align: center; padding: 48px 20px; display: grid; gap: 14px; justify-items: center; }
.history-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 12px; }
.history-card { display: flex; flex-direction: column; gap: 8px; }
.history-card__head { display: flex; justify-content: space-between; align-items: center; }
.history-card__city { font-size: 20px; font-weight: 700; }
.history-card__actions { display: flex; gap: 8px; margin-top: auto; padding-top: 12px; border-top: 0.5px solid var(--ios-border); }
</style>

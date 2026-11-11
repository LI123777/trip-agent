<template>
  <div class="cost-wrap">
    <div class="cost-grid">
      <div class="cost-item">
        <span class="cost-label">门票</span>
        <span class="cost-value">¥{{ breakdown.tickets }}</span>
      </div>
      <div class="cost-item">
        <span class="cost-label">
          酒店（{{ breakdown.hotel_name || breakdown.hotel_level }} × {{ breakdown.hotel_nights }} 晚）
          <span v-if="breakdown.hotel_source_label" :class="['source-tag', sourceClass(breakdown.hotel_source)]">
            {{ breakdown.hotel_source_label }}
          </span>
        </span>
        <span class="cost-value">¥{{ breakdown.hotel }}</span>
        <span v-if="cheapestHotel" class="cost-sub">{{ cheapestHotel }}</span>
      </div>
      <div class="cost-item">
        <span class="cost-label">餐饮</span>
        <span class="cost-value">¥{{ breakdown.meals }}</span>
      </div>
      <div class="cost-item">
        <span class="cost-label">市内交通</span>
        <span class="cost-value">¥{{ breakdown.local_transport }}</span>
      </div>
      <div class="cost-item">
        <span class="cost-label">
          城际路费（{{ breakdown.intercity_mode }}）
          <span v-if="breakdown.intercity_source_label" :class="['source-tag', sourceClass(breakdown.intercity_source)]">
            {{ breakdown.intercity_source_label }}
          </span>
        </span>
        <span class="cost-value">¥{{ breakdown.intercity_transport }}</span>
        <span v-if="roadNote" class="cost-sub">{{ roadNote }}</span>
      </div>
      <div class="cost-item cost-item--total">
        <span class="cost-label">合计</span>
        <span class="cost-value">¥{{ breakdown.total }}</span>
      </div>
      <div class="cost-item">
        <span class="cost-label">预算</span>
        <span class="cost-value">{{ breakdown.budget_cny ? `¥${breakdown.budget_cny}` : '未设置' }}</span>
      </div>
      <div class="cost-item">
        <span class="cost-label">预算余量</span>
        <span :class="['cost-value', breakdown.within_budget ? 'cost-value--ok' : 'cost-value--over']">
          {{ breakdown.budget_cny ? `¥${remaining}` : '-' }}
        </span>
      </div>
    </div>
    <div v-if="breakdown.budget_cny" class="budget-bar-wrap">
      <div class="budget-bar">
        <div :class="['budget-bar__fill', breakdown.within_budget ? 'budget-bar__fill--ok' : 'budget-bar__fill--over']"
             :style="{ width: budgetPercent + '%' }"></div>
      </div>
      <div class="budget-bar-labels">
        <span>已用 {{ budgetPercent }}%</span>
        <span>{{ breakdown.within_budget ? `还可花 ¥${Math.max(remaining, 0)}` : `超预算 ¥${Math.abs(remaining)}` }}</span>
      </div>
    </div>
    <p class="cost-note">
      {{ breakdown.hotel_note || breakdown.assumptions?.hotel }}；{{ breakdown.intercity_note || breakdown.assumptions?.intercity }}
    </p>
    <div class="cost-meta">
      <span>生成耗时 {{ durationMs }}ms</span>
      <span>LLM tokens {{ tokenUsage.total_tokens }}</span>
      <span>LLM 成本 ¥{{ costCny.toFixed(4) }}</span>
      <span>同行 {{ breakdown.travelers }} 人</span>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import type { BudgetBreakdown, Itinerary, TravelRequest } from '../types'

const props = defineProps<{
  itinerary: Itinerary
  request: TravelRequest
  durationMs: number
  costCny: number
  tokenUsage: { total_tokens: number }
}>()

const fallback: BudgetBreakdown = {
  tickets: 0,
  hotel: 0,
  hotel_level: '舒适型',
  hotel_nights: 0,
  hotel_rooms: 1,
  meals: 0,
  local_transport: 0,
  intercity_transport: 0,
  intercity_mode: '未计算',
  travelers: 1,
  total: 0,
  budget_cny: null,
  within_budget: true,
}
const breakdown = computed<BudgetBreakdown>(() => props.itinerary.budget_breakdown ?? fallback)
const remaining = computed(() => (breakdown.value.budget_cny ?? 0) - breakdown.value.total)
const budgetPercent = computed(() => {
  const budget = breakdown.value.budget_cny ?? 0
  if (!budget) return 0
  return Math.min(100, Math.round((breakdown.value.total / budget) * 100))
})
const cheapestHotel = computed(() => {
  const options = breakdown.value.hotel_options ?? []
  if (!options.length) return ''
  const chosen = options.find((item) => item.level === breakdown.value.hotel_level) ?? options[0]
  return chosen.name ? `${chosen.name}${chosen.price_per_night ? ` · ¥${chosen.price_per_night}/晚` : ''}` : ''
})
const roadNote = computed(() => {
  const reference = breakdown.value.intercity_reference ?? {}
  const distance = reference.road_distance_km
  const tolls = reference.road_tolls_cny
  if (distance == null && tolls == null) return ''
  return [distance != null ? `高德路径 ${distance}km` : '', tolls != null ? `过路费 ¥${tolls}` : '']
    .filter(Boolean)
    .join(' · ')
})

function sourceClass(source?: string): string {
  if (source === 'ctrip_api') return 'source-tag--live'
  if (source === 'mcp') return 'source-tag--mcp'
  if (source === 'amap_route') return 'source-tag--amap'
  return 'source-tag--estimate'
}
</script>

<style scoped>
.cost-wrap { display: grid; gap: 10px; }
.budget-bar-wrap { display: grid; gap: 4px; }
.budget-bar { height: 8px; background: #eef2f7; border-radius: 999px; overflow: hidden; }
.budget-bar__fill { height: 100%; border-radius: 999px; transition: width 0.4s ease; }
.budget-bar__fill--ok { background: linear-gradient(90deg, #34c759, #16a34a); }
.budget-bar__fill--over { background: linear-gradient(90deg, #ff9500, #ff3b30); }
.budget-bar-labels { display: flex; justify-content: space-between; font-size: 11px; color: var(--ios-subtext); }
.cost-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 8px; }
.cost-item { display: flex; flex-direction: column; gap: 4px; padding: 10px 12px; border-radius: 8px; background: #f2f2f7; }
.cost-item--total { background: #e8f0ff; }
.cost-label { font-size: 12px; color: var(--ios-subtext); display: flex; flex-wrap: wrap; gap: 4px; align-items: center; }
.cost-value { font-size: 16px; font-weight: 700; color: var(--ios-text); }
.cost-item--total .cost-value { color: var(--ios-blue); }
.cost-value--ok { color: var(--ios-green); }
.cost-value--over { color: var(--ios-red); }
.cost-sub { font-size: 10px; color: var(--ios-subtext); line-height: 1.4; }
.cost-note { margin: 0; font-size: 11px; line-height: 1.6; color: var(--ios-subtext); }
.cost-meta { display: flex; flex-wrap: wrap; gap: 8px 16px; font-size: 12px; color: var(--ios-subtext); }
.source-tag { font-size: 10px; border-radius: 4px; padding: 0 5px; font-weight: 500; }
.source-tag--live { background: #d1fae5; color: #065f46; }
.source-tag--mcp { background: #e0e7ff; color: #3730a3; }
.source-tag--amap { background: #dbeafe; color: #1d4ed8; }
.source-tag--estimate { background: #f3f4f6; color: #6b7280; }
</style>

<template>
  <div class="budget-wrap">
    <div class="budget-grid">
      <div class="budget-item">
        <span class="budget-icon">🎫</span>
        <div>
          <span class="budget-label">景点门票</span>
          <strong class="budget-value">¥{{ breakdown.tickets }}</strong>
        </div>
      </div>
      <div class="budget-item">
        <span class="budget-icon">🏨</span>
        <div>
          <span class="budget-label">酒店住宿</span>
          <strong class="budget-value">¥{{ breakdown.hotel }}</strong>
          <span v-if="breakdown.hotel_source_label" class="budget-source">{{ breakdown.hotel_source_label }}</span>
        </div>
      </div>
      <div class="budget-item">
        <span class="budget-icon">🍜</span>
        <div>
          <span class="budget-label">餐饮费用</span>
          <strong class="budget-value">¥{{ breakdown.meals }}</strong>
        </div>
      </div>
      <div class="budget-item">
        <span class="budget-icon">🚄</span>
        <div>
          <span class="budget-label">交通费用</span>
          <strong class="budget-value">¥{{ transportTotal }}</strong>
          <span v-if="breakdown.intercity_source_label" class="budget-source">{{ breakdown.intercity_source_label }}</span>
        </div>
      </div>
    </div>

    <div class="budget-total">
      <span>预估总费用</span>
      <strong>¥{{ breakdown.total }}</strong>
    </div>

    <div class="budget-foot">
      <span>预算：{{ breakdown.budget_cny ? `¥${breakdown.budget_cny}` : '未设置' }}</span>
      <span v-if="breakdown.budget_cny" :class="breakdown.within_budget ? 'budget-ok' : 'budget-over'">
        {{ breakdown.within_budget ? `余量 ¥${Math.max(remaining, 0)}` : `超预算 ¥${Math.abs(remaining)}` }}
      </span>
      <span>同行 {{ breakdown.travelers }} 人</span>
    </div>
    <p class="budget-note">
      <strong v-if="breakdown.hotel_name">{{ breakdown.hotel_name }}</strong>
      {{ breakdown.hotel_name ? ' · ' : '' }}{{ breakdown.hotel_note }}{{ breakdown.intercity_note ? '；' + breakdown.intercity_note : '' }}
    </p>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import type { BudgetBreakdown, Itinerary, TravelRequest } from '../types'

const props = defineProps<{
  itinerary: Itinerary
  request: TravelRequest
  durationMs?: number
  costCny?: number
  tokenUsage?: { total_tokens: number }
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
const transportTotal = computed(() => (breakdown.value.intercity_transport || 0) + (breakdown.value.local_transport || 0))
</script>

<style scoped>
.budget-wrap { display: grid; gap: 12px; }
.budget-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
.budget-item {
  display: flex; gap: 10px; align-items: flex-start; padding: 12px;
  background: #faf9ff; border: 1px solid #f0ecff; border-radius: 12px;
}
.budget-icon { font-size: 20px; line-height: 1; }
.budget-label { display: block; font-size: 12px; color: var(--ios-subtext); margin-bottom: 4px; }
.budget-value { display: block; font-size: 20px; font-weight: 700; color: var(--violet-700); }
.budget-source { display: block; font-size: 10px; color: #a49bc4; margin-top: 3px; }
.budget-total {
  display: flex; align-items: center; justify-content: space-between;
  padding: 13px 18px; border-radius: 12px; color: #fff;
  background: linear-gradient(135deg, #8f7ee9, #6e5ad9);
  box-shadow: 0 6px 16px rgba(110, 90, 217, 0.24);
}
.budget-total span { font-size: 14px; }
.budget-total strong { font-size: 24px; letter-spacing: 1px; }
.budget-foot { display: flex; flex-wrap: wrap; gap: 8px 16px; font-size: 12px; color: var(--ios-subtext); }
.budget-ok { color: var(--ios-green); }
.budget-over { color: var(--ios-red); }
.budget-note { margin: 0; font-size: 11px; line-height: 1.6; color: #a49bc4; }
@media (max-width: 520px) {
  .budget-grid { grid-template-columns: 1fr; }
}
</style>

<template>
  <div class="budget-wrap">
    <div class="budget-grid">
      <div class="budget-item">
        <span class="budget-label">景点门票</span>
        <strong class="budget-value tabular-nums">¥{{ breakdown.tickets }}</strong>
      </div>
      <div class="budget-item">
        <span class="budget-label">酒店住宿</span>
        <strong class="budget-value tabular-nums">¥{{ breakdown.hotel }}</strong>
      </div>
      <div class="budget-item">
        <span class="budget-label">餐饮费用</span>
        <strong class="budget-value tabular-nums">¥{{ breakdown.meals }}</strong>
      </div>
      <div class="budget-item">
        <span class="budget-label">交通费用</span>
        <strong class="budget-value tabular-nums">¥{{ transportTotal }}</strong>
      </div>
    </div>

    <div class="budget-total">
      <div class="budget-total__label">
        <span>Estimated Total</span>
        <strong>预估总费用</strong>
      </div>
      <strong class="budget-total__amount tabular-nums">¥{{ breakdown.total }}</strong>
    </div>

    <div class="budget-foot tabular-nums">
      <span>预算：{{ breakdown.budget_cny ? `¥${breakdown.budget_cny}` : '未设置' }}</span>
      <span v-if="breakdown.budget_cny" :class="breakdown.within_budget ? 'budget-ok' : 'budget-over'">
        {{ breakdown.within_budget ? `余量 ¥${Math.max(remaining, 0)}` : `超预算 ¥${Math.abs(remaining)}` }}
      </span>
      <span>同行 {{ breakdown.travelers }} 人</span>
    </div>
    <p v-if="breakdown.hotel_name" class="budget-note">住宿参考：{{ breakdown.hotel_name }} · {{ breakdown.hotel_level }}</p>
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
.budget-wrap {
  display: grid;
  gap: 14px;
}

.budget-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}

.budget-item {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 14px 16px;
  background: var(--bg-subtle);
  border: 1px solid var(--border-subtle);
  border-radius: 12px;
}

.budget-label {
  font-size: 12px;
  font-weight: 500;
  color: var(--text-muted);
}

.budget-value {
  font-size: 20px;
  font-weight: 700;
  color: var(--text-primary);
  line-height: 1.2;
}

.budget-total {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 16px 20px;
  border-radius: 14px;
  color: var(--text-inverse);
  background: var(--grad-dusk);
  border: 1px solid rgba(255, 255, 255, 0.14);
}

.budget-total__label {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.budget-total__label span {
  font-size: 10px;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: rgba(255, 255, 255, 0.68);
}

.budget-total__label strong {
  font-size: 14px;
  font-weight: 600;
}

.budget-total__amount {
  font-size: 26px;
  font-weight: 700;
  letter-spacing: -0.02em;
}

.budget-foot {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 16px;
  font-size: 12px;
  color: var(--text-secondary);
}

.budget-ok {
  color: var(--status-success-text);
  font-weight: 600;
}

.budget-over {
  color: var(--status-danger-text);
  font-weight: 600;
}

.budget-note {
  margin: 0;
  font-size: 12px;
  line-height: 1.6;
  color: var(--text-muted);
}

@media (max-width: 520px) {
  .budget-grid {
    grid-template-columns: 1fr;
  }
}
</style>

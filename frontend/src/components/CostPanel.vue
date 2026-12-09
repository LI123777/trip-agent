<template>
  <div class="budget-wrap">
    <div class="budget-grid">
      <div class="budget-item">
        <div class="budget-item__top">
          <span class="budget-label">景点门票</span>
          <span v-if="breakdown.ticket_source_label" class="budget-src">{{ breakdown.ticket_source_label }}</span>
        </div>
        <strong class="budget-value tabular-nums">¥{{ breakdown.tickets }}</strong>
      </div>
      <div class="budget-item">
        <div class="budget-item__top">
          <span class="budget-label">酒店住宿</span>
          <span v-if="breakdown.hotel_source_label" class="budget-src">{{ breakdown.hotel_source_label }}</span>
        </div>
        <strong class="budget-value tabular-nums">¥{{ breakdown.hotel }}</strong>
      </div>
      <div class="budget-item">
        <div class="budget-item__top">
          <span class="budget-label">餐饮费用</span>
        </div>
        <strong class="budget-value tabular-nums">¥{{ breakdown.meals }}</strong>
      </div>
      <div class="budget-item">
        <div class="budget-item__top">
          <span class="budget-label">交通费用</span>
          <span v-if="transportSourceLabel" class="budget-src">{{ transportSourceLabel }}</span>
        </div>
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

    <div v-if="recommendedTrain" class="rail-panel">
      <div class="rail-panel__head">
        <div class="rail-panel__left">
          <span class="rail-chip tabular-nums">{{ recommendedTrain.trip }}</span>
          <span class="rail-source">{{ breakdown.intercity_source_label || 'MCP 实时铁路车次' }}</span>
        </div>
        <strong v-if="recommendedTrain.one_way_cny != null" class="rail-price tabular-nums">
          单程 ¥{{ recommendedTrain.one_way_cny }}
        </strong>
      </div>
      <div class="rail-route tabular-nums">
        <span>{{ recommendedTrain.departure_station || breakdown.intercity_origin }} {{ recommendedTrain.departure_time }}</span>
        <span class="rail-arrow">→</span>
        <span>{{ recommendedTrain.arrival_station || request.city }} {{ recommendedTrain.arrival_time }}</span>
        <span v-if="recommendedTrain.duration_min" class="rail-dur">· 约 {{ formatDuration(recommendedTrain.duration_min) }}</span>
      </div>
      <div v-if="altTrains.length" class="rail-alts tabular-nums">
        备选车次：
        <span v-for="(train, idx) in altTrains" :key="train.trip">
          {{ idx > 0 ? ' · ' : '' }}{{ train.trip }}<template v-if="train.one_way_cny != null"> ¥{{ train.one_way_cny }}</template>
        </span>
      </div>
    </div>

    <p v-if="breakdown.hotel_name" class="budget-note">
      住宿参考：{{ breakdown.hotel_name }} · {{ breakdown.hotel_level }}
      <template v-if="breakdown.hotel_price_per_night">（约 ¥{{ breakdown.hotel_price_per_night }}/晚）</template>
    </p>
    <p v-else-if="breakdown.intercity_note" class="budget-note">{{ breakdown.intercity_note }}</p>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import type { BudgetBreakdown, Itinerary, TrainSchedule, TravelRequest } from '../types'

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
const recommendedTrain = computed<TrainSchedule | null>(
  () => breakdown.value.intercity_recommended_train ?? breakdown.value.intercity_trains?.[0] ?? null,
)
const altTrains = computed<TrainSchedule[]>(() => {
  const list = breakdown.value.intercity_trains ?? []
  const mainTrip = recommendedTrain.value?.trip
  return list.filter((item) => item.trip !== mainTrip).slice(0, 2)
})
const transportSourceLabel = computed(() => {
  const inter = breakdown.value.intercity_source_label
  const local = breakdown.value.local_transport_source_label
  if (breakdown.value.intercity_transport > 0 && inter && inter !== '本地估算') return inter
  if (local && local !== '本地估算') return local
  return inter || local || ''
})

function formatDuration(minutes: number): string {
  const h = Math.floor(minutes / 60)
  const m = minutes % 60
  if (h <= 0) return `${m}分钟`
  return m > 0 ? `${h}小时${m}分` : `${h}小时`
}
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

.budget-item__top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
}

.budget-label {
  font-size: 12px;
  font-weight: 500;
  color: var(--text-muted);
  white-space: nowrap;
}

.budget-src {
  font-size: 11px;
  color: var(--text-muted);
  text-align: right;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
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

.rail-panel {
  display: grid;
  gap: 6px;
  padding: 12px 14px;
  background: var(--bg-subtle);
  border: 1px solid var(--border-subtle);
  border-radius: 12px;
}

.rail-panel__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.rail-panel__left {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.rail-chip {
  font-family: var(--font-mono);
  font-size: 12px;
  font-weight: 600;
  color: var(--color-accent);
  background: var(--color-accent-soft);
  border: 1px solid var(--color-accent-border);
  border-radius: 999px;
  padding: 2px 9px;
}

.rail-source {
  font-size: 11px;
  font-weight: 500;
  color: var(--text-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.rail-price {
  font-size: 13px;
  font-weight: 600;
  color: var(--text-primary);
  white-space: nowrap;
}

.rail-route {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 6px;
  font-size: 12px;
  color: var(--text-secondary);
}

.rail-arrow,
.rail-dur {
  color: var(--text-muted);
}

.rail-alts {
  font-size: 11px;
  color: var(--text-muted);
  line-height: 1.5;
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

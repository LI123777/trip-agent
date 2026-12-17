<template>
  <details class="day-card" :open="day.day === 1">
    <summary class="day-head">
      <div class="day-head__title">
        <span class="day-index tabular-nums">Day {{ day.day }}</span>
        <span class="day-theme">{{ theme }}</span>
      </div>
      <div class="day-head__meta tabular-nums">
        <span>{{ mainSpots.length }} 个景点 · {{ ticketTotal > 0 ? `门票 ¥${ticketTotal}/人` : '门票免费' }}</span>
        <span class="day-toggle">展开 / 收起 ▾</span>
      </div>
    </summary>
    <div class="day-body">
      <div class="info-row">
        <span class="info-label">主要景点</span>
        <div class="info-value">
          <div v-for="spot in mainSpots" :key="spot.poi_id" class="spot-line">
            <img v-if="spot.photo" :src="spot.photo" :alt="spot.name" class="spot-thumb" @error="hideThumb" />
            <span class="spot-time tabular-nums">{{ spot.start }}–{{ spot.end }}</span>
            <strong class="spot-name">{{ spot.name }}</strong>
            <span class="spot-tag">{{ categoryLabel(spot.category) }}</span>
            <span v-if="spot.rating" class="spot-rating tabular-nums">★ {{ spot.rating }}</span>
            <span :class="['spot-ticket', 'tabular-nums', { 'spot-ticket--free': !(spot.ticket_cny > 0) }]">
              {{ spot.ticket_cny > 0 ? `¥${spot.ticket_cny}` : '免费' }}
            </span>
          </div>
          <div v-if="mainSpots.length === 0" class="ios-muted">当天暂无景点安排</div>
        </div>
      </div>
      <div class="info-row">
        <span class="info-label">景点地址</span>
        <div class="info-value">{{ addresses }}</div>
      </div>
      <div class="info-row">
        <span class="info-label">餐饮建议</span>
        <div class="info-value">
          <div v-for="spot in foodSpots" :key="spot.poi_id" class="food-line">
            <strong>{{ spot.name }}</strong>
            <span v-if="spot.address" class="food-address">（{{ spot.address }}）</span>
          </div>
          <div v-if="foodSpots.length === 0">建议在景点周边品尝本地特色</div>
        </div>
      </div>
      <div v-if="hotelName && isOvernight" class="info-row">
        <span class="info-label">住宿安排</span>
        <div class="info-value">{{ hotelName }}<span v-if="hotelLevel">（{{ hotelLevel }}）</span></div>
      </div>
      <div class="info-row">
        <span class="info-label">交通信息</span>
        <div class="info-value">
          <div v-if="transitLegs && transitLegs.length" class="transit-list">
            <div v-for="(leg, idx) in transitLegs" :key="`${leg.from_name}-${leg.to_name}-${idx}`" class="transit-leg">
              <div class="transit-leg__head">
                <span class="transit-leg__route">{{ leg.from_name }} → {{ leg.to_name }}</span>
                <div class="transit-leg__badges tabular-nums">
                  <span class="transit-mode">{{ leg.mode }}</span>
                  <strong class="transit-fare">¥{{ leg.fare_cny }}</strong>
                </div>
              </div>
              <div class="transit-leg__detail tabular-nums">
                <span>{{ leg.lines.length ? leg.lines.join(' → ') : leg.summary }}</span>
                <span v-if="leg.duration_min" class="transit-meta">· 约 {{ leg.duration_min }} 分钟</span>
                <span v-if="leg.taxi_fee_cny" class="transit-meta">· 打车参考 ¥{{ Math.round(leg.taxi_fee_cny) }}</span>
              </div>
            </div>
            <div class="transit-foot tabular-nums">
              当日市内交通约 ¥{{ localTransportPerDay }}
            </div>
          </div>
          <div v-else class="tabular-nums">市内交通约 ¥{{ localTransportPerDay }}/天</div>
        </div>
      </div>
      <div class="info-row">
        <span class="info-label">备注</span>
        <div class="info-value tabular-nums">共 {{ mainSpots.length }} 个景点，{{ ticketTotal > 0 ? `单人门票合计 ¥${ticketTotal}` : '当日景点均免费开放' }}。</div>
      </div>
    </div>
  </details>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import type { DayPlan, LocalTransitLeg } from '../types'

const props = defineProps<{
  day: DayPlan
  hotelName?: string
  hotelLevel?: string
  localTransportPerDay?: number
  totalDays?: number
  transitLegs?: LocalTransitLeg[]
}>()

const mainSpots = computed(() => props.day.spots.filter((spot) => spot.category !== 'food'))
const foodSpots = computed(() => props.day.spots.filter((spot) => spot.category === 'food'))
const ticketTotal = computed(() => mainSpots.value.reduce((sum, spot) => sum + (spot.ticket_cny || 0), 0))
const addresses = computed(() => {
  const unique = Array.from(new Set(mainSpots.value.map((spot) => spot.address).filter(Boolean)))
  return unique.length ? unique.join('；') : '地址待补充'
})
const theme = computed(() => {
  const categories = mainSpots.value.map((spot) => spot.category)
  if (categories.includes('museum') || categories.includes('attraction')) return '历史人文'
  if (categories.includes('park') || categories.includes('nature')) return '自然休闲'
  if (categories.includes('food')) return '美食漫游'
  if (categories.includes('art')) return '艺术展览'
  if (categories.includes('night')) return '夜景漫步'
  return '城市漫游'
})
const localTransportPerDay = computed(() => props.localTransportPerDay ?? 0)
const isOvernight = computed(() => props.totalDays == null || props.day.day < props.totalDays)

const CATEGORY_LABELS: Record<string, string> = {
  attraction: '景点', museum: '博物馆', park: '公园', food: '美食', art: '艺术', night: '夜景',
}
function categoryLabel(category?: string): string {
  return CATEGORY_LABELS[category ?? ''] ?? '景点'
}

function hideThumb(event: Event) {
  ;(event.target as HTMLImageElement).style.display = 'none'
}
</script>

<style scoped>
.day-card {
  border: 1px solid var(--border-default);
  border-radius: 14px;
  overflow: hidden;
  background: var(--bg-surface);
}

.day-card + .day-card {
  margin-top: 12px;
}

.day-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  padding: 14px 18px;
  background: var(--bg-subtle);
  cursor: pointer;
  list-style: none;
  transition: background-color 0.16s ease;
}

.day-head:hover {
  background: var(--bg-surface-hover);
}

.day-head::-webkit-details-marker {
  display: none;
}

.day-head__title {
  display: flex;
  align-items: center;
  gap: 10px;
}

.day-index {
  background: var(--color-primary);
  color: var(--color-on-primary);
  border-radius: 999px;
  padding: 3px 11px;
  font-size: 12px;
  font-weight: 600;
}

.day-theme {
  font-size: 15px;
  font-weight: 600;
  color: var(--text-primary);
}

.day-head__meta {
  display: flex;
  align-items: center;
  gap: 14px;
  font-size: 12px;
  color: var(--text-muted);
}

.day-toggle {
  color: var(--color-accent);
  font-weight: 500;
}

.day-body {
  display: grid;
  padding: 6px 18px 14px;
  border-top: 1px solid var(--border-subtle);
}

.info-row {
  display: grid;
  grid-template-columns: 92px 1fr;
  gap: 12px;
  padding: 12px 0;
  border-bottom: 1px solid var(--border-subtle);
}

.info-row:last-child {
  border-bottom: none;
}

.info-label {
  font-size: 12px;
  font-weight: 500;
  color: var(--text-muted);
}

.info-value {
  font-size: 13px;
  color: var(--text-secondary);
  line-height: 1.7;
}

.spot-line {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}

.spot-line + .spot-line {
  margin-top: 6px;
}

.spot-thumb {
  width: 48px;
  height: 36px;
  object-fit: cover;
  border-radius: 8px;
  border: 1px solid var(--border-default);
  flex-shrink: 0;
}

.spot-time {
  font-family: var(--font-mono);
  font-size: 12px;
  font-weight: 500;
  color: var(--color-accent);
}

.spot-name {
  color: var(--text-primary);
  font-weight: 600;
}

.spot-tag {
  font-size: 11px;
  color: var(--color-accent);
  background: var(--color-accent-soft);
  border: 1px solid var(--color-accent-border);
  border-radius: 999px;
  padding: 1px 8px;
}

.spot-rating {
  font-size: 12px;
  color: var(--status-warning-text);
}

.spot-ticket {
  font-size: 12px;
  color: var(--text-muted);
}

.spot-ticket--free {
  color: var(--status-success-text);
  font-weight: 500;
}

.food-line {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.food-line strong {
  color: var(--text-primary);
}

.food-line + .food-line {
  margin-top: 4px;
}

.food-address {
  color: var(--text-muted);
  font-size: 12px;
}

.transit-list {
  display: grid;
  gap: 8px;
}

.transit-leg {
  display: grid;
  gap: 4px;
  padding: 10px 12px;
  background: var(--bg-subtle);
  border: 1px solid var(--border-subtle);
  border-radius: 10px;
}

.transit-leg__head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.transit-leg__route {
  font-size: 13px;
  font-weight: 600;
  color: var(--text-primary);
}

.transit-leg__badges {
  display: flex;
  align-items: center;
  gap: 8px;
}

.transit-mode {
  font-size: 11px;
  font-weight: 600;
  color: var(--status-info-text);
  background: var(--status-info-bg);
  border-radius: 999px;
  padding: 1px 8px;
}

.transit-fare {
  font-size: 13px;
  font-weight: 600;
  color: var(--text-primary);
}

.transit-leg__detail {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 6px;
  font-size: 12px;
  color: var(--text-secondary);
  line-height: 1.5;
}

.transit-meta,
.transit-foot {
  font-size: 12px;
  color: var(--text-muted);
}

@media (max-width: 640px) {
  .info-row {
    grid-template-columns: 1fr;
    gap: 4px;
  }

  .day-head {
    flex-direction: column;
    align-items: flex-start;
  }
}
</style>

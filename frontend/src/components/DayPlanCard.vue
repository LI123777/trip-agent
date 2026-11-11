<template>
  <details class="day-card" :open="day.day === 1">
    <summary class="day-head">
      <div class="day-head__title">
        <span class="day-index">第 {{ day.day }} 天</span>
        <span class="day-theme">{{ theme }}</span>
      </div>
      <div class="day-head__meta">
        <span>{{ mainSpots.length }} 个景点 · 门票 ¥{{ ticketTotal }}</span>
        <span class="day-toggle">展开 / 收起 ▾</span>
      </div>
    </summary>
    <div class="day-body">
      <div class="info-row">
        <span class="info-label">主要景点</span>
        <div class="info-value">
          <div v-for="spot in mainSpots" :key="spot.poi_id" class="spot-line">
            <img v-if="spot.photo" :src="spot.photo" :alt="spot.name" class="spot-thumb" @error="hideThumb" />
            <span class="spot-time">{{ spot.start }}–{{ spot.end }}</span>
            <strong>{{ spot.name }}</strong>
            <span class="spot-tag">{{ categoryLabel(spot.category) }}</span>
            <span v-if="spot.rating" class="spot-rating">⭐{{ spot.rating }}</span>
            <span class="spot-ticket">¥{{ spot.ticket_cny }}</span>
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
          <div v-if="foodSpots.length === 0">建议在景点周边品尝本地特色（可回规划页添加「美食」偏好）</div>
        </div>
      </div>
      <div v-if="hotelName && isOvernight" class="info-row">
        <span class="info-label">住宿安排</span>
        <div class="info-value">{{ hotelName }}<span v-if="hotelLevel">（{{ hotelLevel }}）</span></div>
      </div>
      <div class="info-row">
        <span class="info-label">交通信息</span>
        <div class="info-value">市内交通估算约 ¥{{ localTransportPerDay }}/天；城际路费见预算明细</div>
      </div>
      <div class="info-row">
        <span class="info-label">备注</span>
        <div class="info-value">共 {{ mainSpots.length }} 个景点，门票 ¥{{ ticketTotal }}；美食推荐见上方「餐饮建议」。出发前建议确认开放时间与预约要求。</div>
      </div>
    </div>
  </details>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import type { DayPlan } from '../types'

const props = defineProps<{
  day: DayPlan
  hotelName?: string
  hotelLevel?: string
  localTransportPerDay?: number
  totalDays?: number
}>()

const ticketTotal = computed(() => props.day.spots.reduce((sum, spot) => sum + (spot.ticket_cny || 0), 0))
const mainSpots = computed(() => props.day.spots.filter((spot) => spot.category !== 'food'))
const foodSpots = computed(() => props.day.spots.filter((spot) => spot.category === 'food'))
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
  (event.target as HTMLImageElement).style.display = 'none'
}
</script>

<style scoped>
.day-card { border: 1px solid #f0ecff; border-radius: 12px; overflow: hidden; background: #fff; }
.day-card + .day-card { margin-top: 10px; }
.day-head {
  display: flex; justify-content: space-between; align-items: center; gap: 12px;
  padding: 12px 14px; background: #faf9ff; cursor: pointer; list-style: none;
}
.day-head::-webkit-details-marker { display: none; }
.day-head__title { display: flex; align-items: center; gap: 10px; }
.day-index {
  background: linear-gradient(135deg, #8f7ee9, #7763d9); color: #fff; border-radius: 7px;
  padding: 3px 10px; font-size: 12px; font-weight: 600;
}
.day-theme { font-size: 14px; font-weight: 600; color: var(--violet-900); }
.day-head__meta { display: flex; align-items: center; gap: 12px; font-size: 12px; color: var(--ios-subtext); }
.day-toggle { color: var(--violet-500); }
.day-body { display: grid; gap: 0; padding: 4px 14px 10px; }
.info-row { display: grid; grid-template-columns: 84px 1fr; gap: 10px; padding: 9px 0; border-bottom: 1px dashed #f1edff; }
.info-row:last-child { border-bottom: none; }
.info-label { font-size: 12px; color: var(--ios-subtext); }
.info-value { font-size: 13px; color: #4b4563; line-height: 1.7; }
.spot-line { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.spot-thumb { width: 46px; height: 34px; object-fit: cover; border-radius: 7px; border: 1px solid #eee9ff; flex-shrink: 0; }
.spot-line + .spot-line { margin-top: 2px; }
.spot-time { font-size: 12px; color: var(--violet-500); font-variant-numeric: tabular-nums; }
.spot-tag { font-size: 10px; color: #7563d8; background: #f1edff; border-radius: 4px; padding: 0 5px; }
.spot-rating { font-size: 11px; color: var(--ios-orange); }
.spot-ticket { font-size: 11px; color: var(--ios-subtext); }
.food-line { display: flex; flex-wrap: wrap; gap: 4px; }
.food-line + .food-line { margin-top: 2px; }
.food-address { color: var(--ios-subtext); font-size: 12px; }
@media (max-width: 640px) {
  .info-row { grid-template-columns: 1fr; gap: 2px; }
  .day-head { flex-direction: column; align-items: flex-start; }
}
</style>

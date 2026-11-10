<template>
  <details class="day-card" :open="day.day === 1">
    <summary class="day-card__head">
      <span>第 {{ day.day }} 天</span>
      <span class="ios-muted">{{ day.spots.length }} 个景点 · 门票 ¥{{ ticketTotal }}</span>
    </summary>
    <div class="day-card__body">
      <div v-for="spot in day.spots" :key="spot.poi_id" class="spot-row">
        <span class="spot-time">{{ spot.start }} – {{ spot.end }}</span>
        <span class="spot-name">{{ spot.name }}</span>
        <span class="spot-meta">
          {{ categoryLabel(spot.category) }}
          <template v-if="spot.rating"> · ⭐ {{ spot.rating }}</template>
          · ¥{{ spot.ticket_cny }}
        </span>
      </div>
      <div v-if="day.spots.length === 0" class="ios-muted">当天暂无安排</div>
    </div>
  </details>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import type { DayPlan } from '../types'

const props = defineProps<{ day: DayPlan }>()

const ticketTotal = computed(() => props.day.spots.reduce((sum, spot) => sum + (spot.ticket_cny || 0), 0))

const CATEGORY_LABELS: Record<string, string> = {
  attraction: '景点', museum: '博物馆', park: '公园', food: '美食', art: '艺术', night: '夜景',
}

function categoryLabel(category?: string): string {
  return CATEGORY_LABELS[category ?? ''] ?? '景点'
}
</script>

<style scoped>
.day-card { border: 0.5px solid var(--ios-border); border-radius: 10px; overflow: hidden; background: #fff; }
.day-card__head {
  display: flex; justify-content: space-between; align-items: center; padding: 12px 14px;
  background: #f2f2f7; font-size: 14px; font-weight: 600; cursor: pointer; list-style: none;
}
.day-card__head::-webkit-details-marker { display: none; }
.day-card__body { display: grid; gap: 10px; padding: 14px; border-top: 0.5px solid var(--ios-border); }
.spot-row { display: grid; grid-template-columns: 130px 1fr; gap: 4px 12px; font-size: 14px; }
.spot-time { color: var(--ios-blue); font-variant-numeric: tabular-nums; }
.spot-name { font-weight: 500; }
.spot-meta { grid-column: 2; font-size: 12px; color: var(--ios-subtext); }
@media (max-width: 640px) {
  .spot-row { grid-template-columns: 1fr; }
  .spot-meta { grid-column: 1; }
}
</style>

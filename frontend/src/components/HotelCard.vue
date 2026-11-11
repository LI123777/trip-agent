<template>
  <div v-if="breakdown && breakdown.hotel_nights > 0" class="hotel-card">
    <div class="hotel-card__main">
      <img v-if="breakdown.hotel_photo && !photoHidden" :src="breakdown.hotel_photo" alt="酒店照片" class="hotel-card__photo" @error="hidePhoto" />
      <div class="hotel-card__info">
        <div class="hotel-card__title-row">
          <span class="hotel-card__name">{{ breakdown.hotel_name || '待推荐酒店' }}</span>
          <span :class="['level-tag', `level-tag--${breakdown.hotel_level}`]">{{ breakdown.hotel_level }}</span>
          <span v-if="breakdown.hotel_source_label" class="source-tag">{{ breakdown.hotel_source_label }}</span>
        </div>
        <div class="hotel-card__meta">
          <span v-if="breakdown.hotel_rating">★ {{ breakdown.hotel_rating }}</span>
          <span v-if="breakdown.hotel_distance_km != null">距市中心 {{ breakdown.hotel_distance_km }}km</span>
          <span>¥{{ breakdown.hotel_price_per_night }}/晚 × {{ breakdown.hotel_nights }} 晚 × {{ breakdown.hotel_rooms }} 间</span>
          <span class="hotel-card__total">¥{{ breakdown.hotel }}</span>
        </div>
        <div v-if="breakdown.hotel_address" class="hotel-card__address">📍 {{ breakdown.hotel_address }}</div>
        <div v-if="breakdown.hotel_tel" class="hotel-card__tel">📞 {{ breakdown.hotel_tel }}</div>
        <p class="hotel-card__note">{{ breakdown.hotel_note }}</p>
      </div>
    </div>
    <div v-if="alternatives.length" class="hotel-card__alts">
      <span class="ios-muted">同档备选：</span>
      <span v-for="item in alternatives" :key="item.name" class="alt-item">
        {{ item.name }} <em v-if="item.rating">★{{ item.rating }}</em> ¥{{ item.price_per_night }}/晚
      </span>
    </div>
  </div>
  <div v-else class="ios-muted">当日往返，无需住宿。</div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import type { BudgetBreakdown } from '../types'

const props = defineProps<{ breakdown: BudgetBreakdown | null | undefined }>()
const photoHidden = ref(false)

const alternatives = computed(() =>
  (props.breakdown?.hotel_options ?? []).filter((item) => item.name && item.name !== props.breakdown?.hotel_name).slice(0, 2),
)

function hidePhoto() {
  photoHidden.value = true
}
</script>

<style scoped>
.hotel-card { display: grid; gap: 10px; }
.hotel-card__main { display: flex; gap: 12px; }
.hotel-card__photo { width: 120px; height: 90px; object-fit: cover; border-radius: 10px; background: #eef2ff; flex-shrink: 0; }
[hidden] { display: none; }
.hotel-card__info { display: grid; gap: 5px; min-width: 0; }
.hotel-card__title-row { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; }
.hotel-card__name { font-size: 15px; font-weight: 700; }
.hotel-card__meta { display: flex; flex-wrap: wrap; gap: 10px; font-size: 12px; color: #3c3c43; align-items: center; }
.hotel-card__total { font-weight: 700; color: var(--ios-blue); }
.hotel-card__address, .hotel-card__tel { font-size: 12px; color: var(--ios-subtext); }
.hotel-card__note { margin: 2px 0 0; font-size: 11px; color: var(--ios-subtext); line-height: 1.5; }
.hotel-card__alts { display: flex; flex-wrap: wrap; gap: 6px 12px; font-size: 11px; color: #3c3c43; border-top: 0.5px solid var(--ios-border); padding-top: 8px; }
.alt-item { background: #f2f2f7; border-radius: 6px; padding: 2px 8px; }
.alt-item em { font-style: normal; color: var(--ios-orange); }
.level-tag { font-size: 10px; padding: 1px 7px; border-radius: 999px; font-weight: 600; white-space: nowrap; }
.level-tag--经济型 { background: #e0f2fe; color: #0369a1; }
.level-tag--舒适型 { background: #dcfce7; color: #166534; }
.level-tag--豪华型 { background: #fef3c7; color: #92400e; }
.source-tag { font-size: 10px; background: #eef2ff; color: #4338ca; border-radius: 4px; padding: 0 5px; }
@media (max-width: 640px) {
  .hotel-card__main { flex-direction: column; }
  .hotel-card__photo { width: 100%; height: 140px; }
}
</style>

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
        <div class="hotel-card__meta tabular-nums">
          <span v-if="breakdown.hotel_rating">★ {{ breakdown.hotel_rating }}</span>
          <span v-if="breakdown.hotel_distance_km != null">距市中心 {{ breakdown.hotel_distance_km }}km</span>
          <span>¥{{ breakdown.hotel_price_per_night }}/晚 × {{ breakdown.hotel_nights }} 晚 × {{ breakdown.hotel_rooms }} 间</span>
          <span class="hotel-card__total">¥{{ breakdown.hotel }}</span>
        </div>
        <div v-if="breakdown.hotel_address" class="hotel-card__address">{{ breakdown.hotel_address }}</div>
        <div v-if="breakdown.hotel_tel" class="hotel-card__tel tabular-nums">{{ breakdown.hotel_tel }}</div>
        <p class="hotel-card__note">{{ breakdown.hotel_note }}</p>
      </div>
    </div>
    <div v-if="alternatives.length" class="hotel-card__alts">
      <span class="ios-muted">同档备选：</span>
      <span v-for="item in alternatives" :key="item.name" class="alt-item tabular-nums">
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
.hotel-card {
  display: grid;
  gap: 12px;
}

.hotel-card__main {
  display: flex;
  gap: 14px;
}

.hotel-card__photo {
  width: 120px;
  height: 90px;
  object-fit: cover;
  border-radius: 10px;
  background: var(--bg-subtle);
  border: 1px solid var(--border-subtle);
  flex-shrink: 0;
}

.hotel-card__info {
  display: grid;
  gap: 6px;
  min-width: 0;
}

.hotel-card__title-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.hotel-card__name {
  font-size: 15px;
  font-weight: 600;
  color: var(--text-primary);
}

.hotel-card__meta {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  font-size: 12px;
  color: var(--text-secondary);
  align-items: center;
}

.hotel-card__total {
  font-weight: 700;
  color: var(--color-accent);
}

.hotel-card__address,
.hotel-card__tel {
  font-size: 12px;
  color: var(--text-muted);
}

.hotel-card__note {
  margin: 2px 0 0;
  font-size: 12px;
  color: var(--text-muted);
  line-height: 1.5;
}

.hotel-card__alts {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 10px;
  font-size: 12px;
  color: var(--text-secondary);
  border-top: 1px solid var(--border-subtle);
  padding-top: 10px;
  align-items: center;
}

.alt-item {
  background: var(--bg-subtle);
  border: 1px solid var(--border-subtle);
  border-radius: 999px;
  padding: 3px 10px;
}

.alt-item em {
  font-style: normal;
  color: var(--status-warning-text);
}

.level-tag {
  font-size: 11px;
  padding: 2px 8px;
  border-radius: 999px;
  font-weight: 600;
  white-space: nowrap;
  border: 1px solid transparent;
}

.level-tag--经济型 {
  background: var(--status-info-bg);
  color: var(--status-info-text);
  border-color: var(--status-info-border);
}

.level-tag--舒适型 {
  background: var(--status-success-bg);
  color: var(--status-success-text);
  border-color: var(--status-success-border);
}

.level-tag--豪华型 {
  background: var(--status-warning-bg);
  color: var(--status-warning-text);
  border-color: var(--status-warning-border);
}

.source-tag {
  font-size: 11px;
  background: var(--color-accent-soft);
  color: var(--color-accent);
  border: 1px solid var(--color-accent-border);
  border-radius: 999px;
  padding: 1px 7px;
}

@media (max-width: 640px) {
  .hotel-card__main {
    flex-direction: column;
  }

  .hotel-card__photo {
    width: 100%;
    height: 140px;
  }
}
</style>

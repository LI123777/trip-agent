<template>
  <section v-if="showCard" class="ios-card full">
    <div class="ios-card__header">
      <span>🔀 多轮版本与变更对比</span>
      <span class="ios-muted">
        <template v-if="revisions.length > 1">共 {{ revisions.length }} 个版本</template>
        <template v-else>本次修订对比</template>
      </span>
    </div>

    <div v-if="revisions.length > 1" class="version-bar">
      <RouterLink
        v-for="item in revisions"
        :key="item.id"
        :to="`/result/${item.id}`"
        :class="['version-pill', { 'version-pill--active': item.id === currentTripId }]"
      >
        <strong>v{{ item.version }}</strong>
        <span>{{ item.revision_note ? item.revision_note.slice(0, 14) : '初始版本' }}</span>
      </RouterLink>
    </div>

    <div v-if="diff" class="diff-body">
      <div class="diff-summary-row">
        <p v-if="revisionNote" class="diff-note">修订要求：「{{ revisionNote }}」</p>
        <span :class="['cost-delta', deltaClass]">
          费用变化：{{ diff.cost_delta_cny > 0 ? '+' : '' }}¥{{ Math.round(diff.cost_delta_cny) }}
        </span>
      </div>
      <p class="diff-summary">{{ diff.summary }}</p>

      <div v-if="diff.days.length" class="diff-days">
        <div v-for="day in diff.days" :key="day.day" class="diff-day">
          <div class="diff-day__title">第 {{ day.day }} 天</div>
          <div class="diff-tags">
            <span v-for="item in day.added" :key="`add-${item.poi_id}`" class="diff-tag diff-tag--add">
              + {{ item.name }}<template v-if="item.start"> ({{ item.start }})</template>
            </span>
            <span v-for="item in day.removed" :key="`rm-${item.poi_id}`" class="diff-tag diff-tag--rm">
              - {{ item.name }}
            </span>
            <span v-for="item in day.time_changed" :key="`tm-${item.poi_id}`" class="diff-tag diff-tag--time">
              🕒 {{ item.name }} {{ item.before_start }}→{{ item.after_start }}
            </span>
          </div>
        </div>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import type { TripDiff, TripRevisionItem } from '../types'

const props = defineProps<{
  currentTripId: number
  revisionNote?: string
  diff?: TripDiff | null
  revisions: TripRevisionItem[]
}>()

const showCard = computed(() => Boolean(props.diff) || props.revisions.length > 1)
const deltaClass = computed(() => {
  const delta = props.diff?.cost_delta_cny ?? 0
  if (delta < 0) return 'cost-delta--down'
  if (delta > 0) return 'cost-delta--up'
  return ''
})
</script>

<style scoped>
.version-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 12px;
}
.version-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 5px 12px;
  border-radius: 999px;
  border: 1px solid #e4ddff;
  background: #faf9ff;
  color: #5b5377;
  font-size: 12px;
  transition: all 0.15s ease;
}
.version-pill--active {
  background: linear-gradient(135deg, #8a77e8, #6e5ad9);
  border-color: transparent;
  color: #fff;
}
.diff-body {
  display: grid;
  gap: 8px;
}
.diff-summary-row {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
}
.diff-note {
  margin: 0;
  font-size: 13px;
  font-weight: 600;
  color: var(--violet-900);
}
.diff-summary {
  margin: 0;
  font-size: 13px;
  color: #5f5878;
  line-height: 1.6;
}
.cost-delta {
  font-size: 12px;
  font-weight: 600;
  padding: 2px 10px;
  border-radius: 999px;
  background: #f1edff;
  color: var(--violet-700);
}
.cost-delta--down {
  background: #e6f8ef;
  color: #1f8a5b;
}
.cost-delta--up {
  background: #fff3e2;
  color: #a86816;
}
.diff-days {
  display: grid;
  gap: 8px;
  margin-top: 2px;
}
.diff-day {
  padding: 8px 12px;
  border-radius: 10px;
  background: #faf9ff;
  border: 1px solid #f0ecff;
}
.diff-day__title {
  font-size: 12px;
  font-weight: 700;
  color: var(--violet-700);
  margin-bottom: 6px;
}
.diff-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.diff-tag {
  font-size: 12px;
  padding: 3px 9px;
  border-radius: 999px;
}
.diff-tag--add {
  background: #e6f8ef;
  color: #1c7c52;
}
.diff-tag--rm {
  background: #fdecef;
  color: #b33a51;
}
.diff-tag--time {
  background: #eef2ff;
  color: #4338ca;
}
</style>

<template>
  <section v-if="showCard" class="ios-card full">
    <div class="ios-card__header">
      <div class="card-head__left">
        <span class="card-head__eyebrow">Version History & Diff</span>
        <h2 class="card-head__title">多轮版本与变更对比</h2>
      </div>
      <span class="ios-muted tabular-nums">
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
        <strong class="tabular-nums">v{{ item.version }}</strong>
        <span>{{ item.revision_note ? item.revision_note.slice(0, 14) : '初始版本' }}</span>
      </RouterLink>
    </div>

    <div v-if="diff" class="diff-body">
      <div class="diff-summary-row">
        <p v-if="revisionNote" class="diff-note">修订要求：「{{ revisionNote }}」</p>
        <span :class="['cost-delta', deltaClass, 'tabular-nums']">
          费用变化：{{ diff.cost_delta_cny > 0 ? '+' : '' }}¥{{ Math.round(diff.cost_delta_cny) }}
        </span>
      </div>
      <p class="diff-summary">{{ diff.summary }}</p>

      <div v-if="diff.days.length" class="diff-days">
        <div v-for="day in diff.days" :key="day.day" class="diff-day">
          <div class="diff-day__title tabular-nums">第 {{ day.day }} 天</div>
          <div class="diff-tags">
            <span v-for="item in day.added" :key="`add-${item.poi_id}`" class="diff-tag diff-tag--add">
              + {{ item.name }}<template v-if="item.start"> ({{ item.start }})</template>
            </span>
            <span v-for="item in day.removed" :key="`rm-${item.poi_id}`" class="diff-tag diff-tag--rm">
              - {{ item.name }}
            </span>
            <span v-for="item in day.time_changed" :key="`tm-${item.poi_id}`" class="diff-tag diff-tag--time tabular-nums">
              {{ item.name }} {{ item.before_start }}→{{ item.after_start }}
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
  margin-bottom: 16px;
}

.version-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 6px 14px;
  border-radius: 999px;
  border: 1px solid var(--border-default);
  background: var(--bg-subtle);
  color: var(--text-secondary);
  font-size: 12px;
  transition: all 0.16s ease;
}

.version-pill:hover {
  border-color: var(--border-strong);
  color: var(--text-primary);
  opacity: 1;
}

.version-pill--active {
  background: var(--color-primary);
  border-color: var(--color-primary);
  color: var(--color-on-primary);
}

.version-pill--active:hover {
  color: var(--color-on-primary);
}

.diff-body {
  display: grid;
  gap: 10px;
}

.diff-summary-row {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
}

.diff-note {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
  color: var(--text-primary);
}

.diff-summary {
  margin: 0;
  font-size: 13px;
  color: var(--text-secondary);
  line-height: 1.65;
}

.cost-delta {
  font-size: 12px;
  font-weight: 600;
  padding: 3px 11px;
  border-radius: 999px;
  background: var(--color-accent-soft);
  border: 1px solid var(--color-accent-border);
  color: var(--color-accent);
}

.cost-delta--down {
  background: var(--status-success-bg);
  border-color: var(--status-success-border);
  color: var(--status-success-text);
}

.cost-delta--up {
  background: var(--status-warning-bg);
  border-color: var(--status-warning-border);
  color: var(--status-warning-text);
}

.diff-days {
  display: grid;
  gap: 10px;
  margin-top: 4px;
}

.diff-day {
  padding: 12px 14px;
  border-radius: 12px;
  background: var(--bg-subtle);
  border: 1px solid var(--border-subtle);
}

.diff-day__title {
  font-size: 12px;
  font-weight: 600;
  color: var(--text-primary);
  margin-bottom: 8px;
}

.diff-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.diff-tag {
  font-size: 12px;
  font-weight: 500;
  padding: 3px 10px;
  border-radius: 999px;
  border: 1px solid transparent;
}

.diff-tag--add {
  background: var(--status-success-bg);
  border-color: var(--status-success-border);
  color: var(--status-success-text);
}

.diff-tag--rm {
  background: var(--status-danger-bg);
  border-color: var(--status-danger-border);
  color: var(--status-danger-text);
}

.diff-tag--time {
  background: var(--status-info-bg);
  border-color: var(--status-info-border);
  color: var(--status-info-text);
}
</style>

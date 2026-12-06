<template>
  <div class="check-list">
    <div v-for="item in checks" :key="item.check" class="check-row">
      <span :class="['check-icon', item.ok ? 'check-icon--ok' : 'check-icon--fail']">{{ item.ok ? '✓' : '✕' }}</span>
      <span class="check-name">{{ labelOf(item.check) }}</span>
      <span v-if="!item.ok" class="check-detail">{{ item.error_type || item.detail || '未通过' }}</span>
    </div>
  </div>
</template>

<script setup lang="ts">
import type { CheckResult } from '../types'

defineProps<{ checks: CheckResult[] }>()

const LABELS: Record<string, string> = {
  schema_valid: '结构合法',
  city_consistency: '城市一致',
  poi_exists: '景点存在',
  day_count_ok: '天数匹配',
  no_duplicate: '无重复景点',
  budget_ok: '预算内',
  interest_match: '兴趣匹配',
  time_feasible: '时间可行',
}

function labelOf(name: string): string {
  return LABELS[name] ?? name
}
</script>

<style scoped>
.check-list {
  display: grid;
  gap: 8px;
}

.check-row {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 13px;
}

.check-icon {
  width: 20px;
  height: 20px;
  border-radius: 50%;
  display: grid;
  place-items: center;
  font-size: 11px;
  font-weight: 700;
  flex-shrink: 0;
  border: 1px solid transparent;
}

.check-icon--ok {
  background: var(--status-success-bg);
  color: var(--status-success-text);
  border-color: var(--status-success-border);
}

.check-icon--fail {
  background: var(--status-danger-bg);
  color: var(--status-danger-text);
  border-color: var(--status-danger-border);
}

.check-name {
  color: var(--text-primary);
}

.check-detail {
  color: var(--status-danger-text);
  font-size: 12px;
}
</style>

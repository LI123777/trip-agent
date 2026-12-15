<template>
  <div v-if="violations.length" class="banner">
    <strong>行程提醒</strong>
    <ul>
      <li v-for="(item, index) in violations" :key="index">
        {{ item.detail || '部分行程细节建议留意' }} <em v-if="item.evidence">{{ item.evidence }}</em>
      </li>
    </ul>
  </div>
</template>

<script setup lang="ts">
import type { Violation } from '../types'

defineProps<{ violations: Violation[] }>()
</script>

<style scoped>
.banner {
  margin-top: 12px;
  background: var(--status-warning-bg);
  border: 1px solid var(--status-warning-border);
  border-radius: 12px;
  padding: 12px 16px;
  font-size: 13px;
  color: var(--status-warning-text);
}

.banner ul {
  margin: 8px 0 0;
  padding-left: 18px;
  line-height: 1.7;
}
</style>

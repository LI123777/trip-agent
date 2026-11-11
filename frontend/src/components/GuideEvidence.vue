<template>
  <div v-if="hits.length" class="guide-list">
    <div v-for="(hit, index) in uniqueHits" :key="hit.id ?? index" class="guide-item">
      <div class="guide-text">{{ hit.text.slice(0, 180) }}{{ hit.text.length > 180 ? '…' : '' }}</div>
      <div class="guide-meta">
        <span v-if="hit.metadata?.platform"
              :class="['guide-platform', hit.metadata.platform === '本地数据' ? 'guide-platform--local' : 'guide-platform--xhs']">
          {{ hit.metadata.platform }}
        </span>
        <span>{{ hit.metadata?.title || hit.metadata?.source || '攻略' }}</span>
        <span v-if="hit.metadata?.city"> · {{ hit.metadata.city }}</span>
        <span v-if="hit.score != null"> · 相关度 {{ hit.score.toFixed(2) }}</span>
        <a v-if="hit.metadata?.source_url" :href="hit.metadata.source_url" target="_blank" rel="noreferrer" class="guide-link">原文</a>
      </div>
    </div>
  </div>
  <div v-else class="ios-muted">暂无攻略引用</div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import type { GuideHit } from '../types'

const props = defineProps<{ hits: GuideHit[] }>()

// 同一份攻略文件只展示一次（不同小节会命中多个 chunk）
const uniqueHits = computed(() => {
  const seen = new Set<string>()
  const result: GuideHit[] = []
  for (const hit of props.hits) {
    const key = hit.metadata?.source || hit.metadata?.title || hit.id || ''
    if (seen.has(key)) continue
    seen.add(key)
    result.push(hit)
    if (result.length >= 3) break
  }
  return result
})
</script>

<style scoped>
.guide-list { display: grid; gap: 10px; }
.guide-item { padding: 10px 12px; border-radius: 10px; background: #f2f2f7; }
.guide-text { font-size: 13px; line-height: 1.7; color: #3c3c43; }
.guide-meta { margin-top: 6px; font-size: 11px; color: var(--ios-subtext); display: flex; flex-wrap: wrap; gap: 4px; align-items: center; }
.guide-platform { border-radius: 4px; padding: 0 5px; font-weight: 600; }
.guide-platform--xhs { background: #ffe8e8; color: #d43f3a; }
.guide-platform--local { background: #e0f2fe; color: #0369a1; }
.guide-link { color: var(--ios-blue); margin-left: 4px; }
</style>

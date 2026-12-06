<template>
  <div v-if="displayHits.length" class="guide-list">
    <article v-for="(hit, index) in displayHits" :key="hit.hit.id ?? index" class="guide-item">
      <div class="guide-text">{{ hit.cleanText.slice(0, 160) }}{{ hit.cleanText.length > 160 ? '…' : '' }}</div>
      <div class="guide-meta">
        <span
          v-if="hit.hit.metadata?.platform"
          :class="['guide-platform', hit.hit.metadata.platform === '本地数据' ? 'guide-platform--local' : 'guide-platform--xhs']"
        >
          {{ hit.hit.metadata.platform }}
        </span>
        <span class="guide-title">{{ cleanTitle(hit.hit.metadata?.title || hit.hit.metadata?.source || '攻略') }}</span>
        <span v-if="hit.hit.metadata?.city">· {{ hit.hit.metadata.city }}</span>
        <a v-if="hit.hit.metadata?.source_url" :href="hit.hit.metadata.source_url" target="_blank" rel="noreferrer" class="guide-link">
          查看原文 ↗
        </a>
      </div>
    </article>
  </div>
  <div v-else class="ios-muted">暂无攻略参考</div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import type { GuideHit } from '../types'

const props = defineProps<{ hits: GuideHit[] }>()

function cleanTitle(title: string): string {
  return title.replace(/^#+\s*/, '').replace(/攻略摘要.*$/, '攻略摘要').replace(/[_*`>]/g, '').trim() || '攻略'
}

// 去掉标题/引用/来源链接/版权/检索说明等内部文本，只留用户能看懂的攻略内容
function cleanGuideText(text: string): string {
  const kept = text
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean)
    .filter((line) => !/^(#|>)/.test(line))
    .filter((line) => !/https?:\/\//.test(line))
    .filter((line) => !/(说明：|版权归|RAG|检索|非原文|仅供溯源|摘要（整理|参考来源)/.test(line))
  return kept.join(' ').replace(/[#>*`]/g, '').replace(/^[-\s]+/, '').replace(/\s+/g, ' ').trim()
}

// 同一份攻略文件只展示一次，并优先选内容最完整的一段（跳过摘要/来源等说明段）
const displayHits = computed(() => {
  const best = new Map<string, { hit: GuideHit; cleanText: string }>()
  for (const hit of props.hits) {
    const key = hit.metadata?.source || hit.metadata?.title || hit.id || ''
    const cleanText = cleanGuideText(hit.text)
    if (!cleanText) continue
    const existing = best.get(key)
    if (!existing || cleanText.length > existing.cleanText.length) best.set(key, { hit, cleanText })
  }
  return [...best.values()].slice(0, 3)
})
</script>

<style scoped>
.guide-list {
  display: grid;
  gap: 12px;
}

.guide-item {
  padding: 14px 16px;
  border-radius: 12px;
  background: var(--bg-subtle);
  border: 1px solid var(--border-subtle);
}

.guide-text {
  font-size: 13px;
  line-height: 1.75;
  color: var(--text-secondary);
}

.guide-meta {
  margin-top: 10px;
  font-size: 12px;
  color: var(--text-muted);
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
}

.guide-title {
  color: var(--text-primary);
  font-weight: 500;
}

.guide-platform {
  border-radius: 999px;
  padding: 2px 8px;
  font-size: 11px;
  font-weight: 600;
  border: 1px solid transparent;
}

.guide-platform--xhs {
  background: var(--status-danger-bg);
  color: var(--status-danger-text);
  border-color: var(--status-danger-border);
}

.guide-platform--local {
  background: var(--color-accent-soft);
  color: var(--color-accent);
  border-color: var(--color-accent-border);
}

.guide-link {
  color: var(--color-accent);
  font-weight: 500;
  margin-left: auto;
}
</style>

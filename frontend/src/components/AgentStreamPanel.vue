<template>
  <div class="stream-panel">
    <div class="stream-panel__head">
      <div class="stream-panel__title">
        <span class="stream-spinner"></span>
        <span>{{ title }}</span>
      </div>
      <div class="stream-panel__meta tabular-nums">
        <span>{{ elapsedSec }}s</span>
        <button v-if="cancelable" type="button" class="ios-btn ios-btn--ghost ios-btn--sm" @click="$emit('cancel')">取消</button>
      </div>
    </div>

    <div v-if="steps.length" class="stream-list">
      <div
        v-for="(step, idx) in steps"
        :key="`${idx}-${step.step}-${step.node}-${step.tool}`"
        :class="['stream-item', { 'stream-item--fail': !step.ok }]"
      >
        <span class="stream-item__badge tabular-nums">{{ idx + 1 }}</span>
        <div class="stream-item__content">
          <div class="stream-item__row">
            <strong>{{ labelOf(step) }}</strong>
          </div>
          <p>{{ detailOf(step) }}</p>
        </div>
      </div>
    </div>
    <p v-else class="stream-empty">正在为你整理行程信息…</p>
  </div>
</template>

<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import type { AgentTraceStep } from '../types'

defineProps<{
  title: string
  steps: AgentTraceStep[]
  cancelable?: boolean
}>()

defineEmits<{ cancel: [] }>()

const elapsedSec = ref(0)
let timer: number | null = null

const TOOL_LABELS: Record<string, string> = {
  search_pois: '筛选当地景点',
  get_weather: '查看天气预报',
  search_guides: '参考旅行攻略',
  get_hotels: '挑选合适酒店',
  optimize_schedule: '智能编排路线与时间',
  submit_itinerary: '核对行程与预算',
  preflight: '核对出行需求',
  mcp_pool: '准备实时出行信息',
  context: '整理行程信息',
  merge_days: '补全每日行程',
  llm: '构思行程方案',
}

function toolDisplayName(name: string): string {
  if (TOOL_LABELS[name]) return TOOL_LABELS[name]
  if (name.startsWith('mcp__')) return '查询实时出行信息'
  return '处理行程信息'
}

function labelOf(step: AgentTraceStep): string {
  if (step.node === 'preflight') return '核对出行需求'
  if (step.node === 'mcp_discover') return '准备实时出行信息'
  if (step.node === 'context_trim') return '整理行程信息'
  if (step.node === 'guardrail') return '补全每日行程'
  if (step.node === 'plan') {
    const calls = (step.detail?.tool_calls as string[] | undefined) ?? []
    return calls.length ? `正在进行：${calls.map(toolDisplayName).join('、')}` : '正在规划方案'
  }
  if (step.node === 'tool') return toolDisplayName(step.tool)
  if (step.node === 'error') return '规划遇到一点问题'
  return '处理中'
}

function detailOf(step: AgentTraceStep): string {
  const detail = (step.detail ?? {}) as Record<string, any>
  if (step.node === 'preflight') return String(detail.message || '请检查输入信息后重试')
  if (step.node === 'mcp_discover') return '已接入实时交通与票务查询'
  if (step.node === 'context_trim') return '已精简历史记录，继续为您优化'
  if (step.node === 'plan') return '正在结合您的偏好安排行程'
  if (step.tool === 'search_pois') {
    const names = (detail.names as string[] | undefined) ?? []
    return names.length ? `已筛选：${names.slice(0, 3).join('、')} 等 ${detail.count ?? names.length} 处` : `找到 ${detail.count ?? 0} 处候选景点`
  }
  if (step.tool === 'optimize_schedule') {
    if (step.ok) return `已生成顺路日程（每日 ${detail.earliest_start || '09:00'} 后出发）`
    return '正在为您重新权衡时间与景点组合'
  }
  if (step.tool === 'submit_itinerary') {
    if (step.ok) return '时间、路线与预算均已核对通过'
    return '发现细节可进一步优化，正在微调'
  }
  if (step.tool.startsWith('mcp__')) {
    return step.ok ? '已获取最新出行参考' : '实时查询暂不可用，已切换常规方案'
  }
  return step.ok ? '已完成' : '正在自动调整方案'
}

onMounted(() => {
  timer = window.setInterval(() => {
    elapsedSec.value += 1
  }, 1000)
})

onBeforeUnmount(() => {
  if (timer !== null) window.clearInterval(timer)
})
</script>

<style scoped>
.stream-panel {
  width: 100%;
  text-align: left;
  background: var(--bg-surface);
  border-radius: var(--radius-card);
  border: 1px solid var(--border-default);
  padding: 20px 22px;
}

.stream-panel__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding-bottom: 14px;
  margin-bottom: 14px;
  border-bottom: 1px solid var(--border-subtle);
}

.stream-panel__title {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 15px;
  font-weight: 600;
  color: var(--text-primary);
}

.stream-panel__meta {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 12px;
  font-family: var(--font-mono);
  color: var(--text-muted);
}

.stream-spinner {
  width: 16px;
  height: 16px;
  border: 2px solid var(--border-default);
  border-top-color: var(--color-accent);
  border-radius: 50%;
  animation: stream-spin 0.8s linear infinite;
  flex-shrink: 0;
}

@keyframes stream-spin {
  to { transform: rotate(360deg); }
}

.stream-list {
  display: grid;
  gap: 8px;
  max-height: 320px;
  overflow-y: auto;
  padding-right: 4px;
}

.stream-item {
  display: flex;
  gap: 10px;
  align-items: flex-start;
  padding: 10px 12px;
  border-radius: 10px;
  background: var(--bg-subtle);
  border: 1px solid var(--border-subtle);
}

.stream-item--fail {
  background: var(--status-warning-bg);
  border-color: var(--status-warning-border);
}

.stream-item__badge {
  width: 22px;
  height: 22px;
  flex: 0 0 22px;
  border-radius: 50%;
  background: var(--color-accent-soft);
  border: 1px solid var(--color-accent-border);
  color: var(--color-accent);
  font-size: 11px;
  font-weight: 700;
  display: grid;
  place-items: center;
}

.stream-item--fail .stream-item__badge {
  background: var(--status-warning-bg);
  border-color: var(--status-warning-border);
  color: var(--status-warning-text);
}

.stream-item__content {
  flex: 1;
  min-width: 0;
}

.stream-item__row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
}

.stream-item__row strong {
  font-size: 13px;
  font-weight: 600;
  color: var(--text-primary);
}

.stream-item__ms {
  font-family: var(--font-mono);
  font-size: 11px;
  color: var(--text-muted);
}

.stream-item__content p {
  margin: 3px 0 0;
  font-size: 12px;
  color: var(--text-secondary);
  line-height: 1.55;
}

.stream-empty {
  margin: 8px 0 2px;
  font-size: 13px;
  color: var(--text-muted);
}
</style>

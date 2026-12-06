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
        <span class="stream-item__badge tabular-nums">{{ step.step }}</span>
        <div class="stream-item__content">
          <div class="stream-item__row">
            <strong>{{ labelOf(step) }}</strong>
            <span v-if="step.latency_ms" class="stream-item__ms tabular-nums">{{ step.latency_ms }}ms</span>
          </div>
          <p>{{ detailOf(step) }}</p>
        </div>
      </div>
    </div>
    <p v-else class="stream-empty">正在连接规划引擎并准备上下文…</p>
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
  search_pois: '搜索景点 POI',
  get_weather: '查询天气',
  search_guides: '检索 RAG 攻略',
  get_hotels: '查询真实酒店',
  optimize_schedule: 'CP-SAT 精确求解排程',
  submit_itinerary: '提交并执行 8 类硬校验',
  preflight: '请求预检护栏',
  mcp_pool: '动态挂载 MCP 工具',
  context: '上下文压缩',
  merge_days: '确定性护栏补全',
  llm: '模型规划决策',
}

function toolDisplayName(name: string): string {
  if (TOOL_LABELS[name]) return TOOL_LABELS[name]
  if (name.startsWith('mcp__')) {
    const parts = name.split('__')
    return `外部 MCP (${parts[1] || 'ext'}:${parts[2] || name})`
  }
  return name
}

function labelOf(step: AgentTraceStep): string {
  if (step.node === 'preflight') return '请求预检拦截'
  if (step.node === 'mcp_discover') return '动态挂载 MCP 工具'
  if (step.node === 'context_trim') return '上下文窗口压缩'
  if (step.node === 'guardrail') return '确定性护栏修正'
  if (step.node === 'plan') {
    const calls = (step.detail?.tool_calls as string[] | undefined) ?? []
    return calls.length ? `模型决定调用：${calls.map(toolDisplayName).join('、')}` : '模型规划中'
  }
  if (step.node === 'tool') return toolDisplayName(step.tool)
  if (step.node === 'error') return '执行异常'
  return step.node
}

function detailOf(step: AgentTraceStep): string {
  const detail = (step.detail ?? {}) as Record<string, any>
  if (step.node === 'preflight') return String(detail.message || '请求未通过预检')
  if (step.node === 'mcp_discover') {
    const tools = (detail.tools as string[] | undefined) ?? []
    return `已发现 ${tools.length} 个 MCP 工具：${tools.join('、')}`
  }
  if (step.node === 'context_trim') {
    return `折叠 ${detail.compressed_count ?? 0} 条历史工具结果（${detail.chars_before} → ${detail.chars_after} 字符）`
  }
  if (step.node === 'plan') {
    const calls = (detail.tool_calls as string[] | undefined) ?? []
    return calls.length > 1 ? `本轮将并行/顺序执行 ${calls.length} 个工具` : '等待工具执行结果'
  }
  if (step.tool === 'search_pois') {
    const names = (detail.names as string[] | undefined) ?? []
    return `「${detail.keyword || detail.category || '全部'}」命中 ${detail.count ?? 0} 个点位${names.length ? `：${names.slice(0, 3).join('、')}` : ''}`
  }
  if (step.tool === 'optimize_schedule') {
    if (step.ok) {
      return `CP-SAT 求解完成（${detail.solve_ms ?? 0}ms），出发 ${detail.earliest_start || '09:00'}，硬校验 ${detail.checks_passed ?? 0}/${detail.checks_total ?? 8}`
    }
    const diag = (detail.diagnosis as { message?: string } | undefined)?.message
    return diag || '求解约束冲突，Agent 正在根据诊断松弛重试'
  }
  if (step.tool === 'submit_itinerary') {
    if (step.ok) return detail.use_solved ? '使用 CP-SAT 最优解直接提交，8/8 硬校验通过' : '8/8 硬校验全部通过'
    const violations = (detail.violations as Array<{ detail?: string; check?: string }> | undefined) ?? []
    return violations.length ? `待修复：${violations.map((v) => v.detail || v.check).slice(0, 2).join('；')}` : '校验未通过，继续修复'
  }
  if (step.tool.startsWith('mcp__')) {
    return step.ok ? `MCP 工具 ${detail.tool || ''} 返回成功` : `已降级：${detail.error || 'MCP 暂不可用'}`
  }
  return step.ok ? '完成' : String(detail.error || step.error_type || '失败')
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

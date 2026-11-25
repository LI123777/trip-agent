<template>
  <section v-if="loading" class="result-shell">
    <div class="side-placeholder"></div>
    <div class="result-grid">
      <div class="ios-card skeleton" style="grid-column: span 7; height: 220px"></div>
      <div class="ios-card skeleton" style="grid-column: span 5; height: 220px"></div>
      <div class="ios-card skeleton" style="grid-column: span 7; height: 300px"></div>
      <div class="ios-card skeleton" style="grid-column: span 5; height: 300px"></div>
      <div class="ios-card skeleton" style="grid-column: 1 / -1; height: 260px"></div>
    </div>
  </section>

  <section v-else-if="error" class="ios-card error-card">
    <p class="error-text">{{ error }}</p>
    <RouterLink class="ios-btn ios-btn--primary" to="/">返回规划页</RouterLink>
  </section>

  <section v-else-if="trip" class="result-shell">
    <SideNav :trip-id="trip.id" :saved-message="savedMessage" :show-agent="agentTrace.length > 0" @save="saveTrip" @pdf="printPdf" />

    <div class="result-main">
      <div class="result-grid">
        <!-- 行程概览 -->
        <section id="overview" class="ios-card plan-card">
          <div class="ios-card__header">
            <span>🧭 行程概览</span>
            <span :class="['status-pill', statusClass]">{{ statusLabel }}</span>
          </div>
          <div class="plan-meta">
            <div class="meta-item"><span>行程 ID</span><strong>{{ trip.id }}</strong></div>
            <div class="meta-item"><span>日期</span><strong>{{ dateRange }}</strong></div>
            <div class="meta-item"><span>地点</span><strong>{{ trip.request.city }}</strong></div>
          </div>
          <p class="plan-summary">{{ summary }}</p>
          <div class="tips-box">
            <h4>旅行提示</h4>
            <ul>
              <li v-for="(tip, index) in tips" :key="index">{{ tip }}</li>
            </ul>
          </div>
          <details class="checks">
            <summary>行程检查 · 通过 {{ passedChecks }}/{{ trip.checks.length }}</summary>
            <CheckList :checks="trip.checks" />
          </details>
          <ViolationBanner :violations="trip.violations" />
        </section>

        <!-- 预算明细 -->
        <section id="budget" class="ios-card budget-card">
          <div class="ios-card__header"><span>💰 预算明细</span><span class="ios-muted">{{ trip.request.hotel_level || '舒适型' }}</span></div>
          <CostPanel
            :itinerary="trip.itinerary"
            :request="trip.request"
            :duration-ms="trip.duration_ms"
            :cost-cny="trip.cost_cny"
            :token-usage="trip.token_usage"
          />
        </section>

        <!-- 多轮版本链与本次修订 Diff -->
        <RevisionDiffCard
          :current-trip-id="trip.id"
          :revision-note="trip.revision_note"
          :diff="trip.diff"
          :revisions="trip.revisions ?? []"
        />

        <!-- 景点地图 -->
        <section id="map" class="ios-card map-card">
          <div class="ios-card__header"><span>🗺️ 景点地图</span><span class="ios-muted">{{ mapPoints.length }} 个点位</span></div>
          <AmapTripMap :points="mapPoints" />
        </section>

        <!-- 天气 -->
        <section id="weather" class="ios-card weather-card">
          <div class="ios-card__header"><span>☀️ 天气信息</span><span class="ios-muted">未来 5 天</span></div>
          <WeatherPanel :city="trip.request.city" />
        </section>

        <!-- 攻略引用 -->
        <section class="ios-card full">
          <div class="ios-card__header"><span>📚 攻略参考</span><span class="ios-muted">本地 / 小红书</span></div>
          <GuideEvidence :hits="guides" />
        </section>

        <!-- Agent 过程 -->
        <section v-if="agentTrace.length" id="agent" class="ios-card full">
          <div class="ios-card__header">
            <span>🧠 Agent 过程</span>
            <span class="ios-muted">{{ agentTrace.length }} 步 · {{ toolCallCount }} 次工具调用</span>
          </div>
          <div class="agent-timeline">
            <div v-for="step in agentTrace" :key="`${step.step}-${step.node}-${step.tool}`" :class="['agent-step', { 'agent-step--fail': !step.ok }]">
              <div class="agent-step__dot">{{ step.step }}</div>
              <div class="agent-step__body">
                <div class="agent-step__head">
                  <strong>{{ traceTitle(step) }}</strong>
                  <span :class="['status-pill', step.ok ? 'status-pill--success' : 'status-pill--partial']">{{ step.ok ? '完成' : '待处理' }}</span>
                </div>
                <p>{{ traceDetail(step) }}</p>
              </div>
            </div>
          </div>
        </section>

        <!-- 智能调整 -->
        <section id="adjust" class="ios-card full">
          <div class="ios-card__header"><span>🧩 智能调整行程</span><span class="ios-muted">支持局部锁定 + 实时流式修订</span></div>
          <div class="adjust-grid">
            <div>
              <label class="ios-label">调整范围</label>
              <select v-model="adjustScope" class="ios-select">
                <option>全部行程</option>
                <option v-for="day in trip.itinerary.days" :key="day.day">第{{ day.day }}天</option>
              </select>
            </div>
            <div>
              <label class="ios-label">修订引擎</label>
              <select v-model="adjustEngine" class="ios-select">
                <option value="hybrid">智能协同（Agent + CP-SAT）</option>
                <option value="agent">纯 Agent（ReAct）</option>
              </select>
            </div>
            <button class="ios-btn ios-btn--primary adjust-btn" :disabled="revising" @click="revise">
              {{ revising ? '流式调整中…' : '让 Agent 调整' }}
            </button>
          </div>
          <label class="ios-label" style="margin-top: 12px">调整说明</label>
          <textarea v-model="adjustNote" class="ios-textarea" rows="3" placeholder="例如：第 1 天别太早起，把博物馆换成户外景点" />
          <div v-if="revising" style="margin-top: 12px">
            <AgentStreamPanel
              title="正在流式修订行程…"
              :steps="reviseSteps"
              cancelable
              @cancel="cancelRevise"
            />
          </div>
          <p v-if="adjustError" class="error-text" style="margin: 8px 0 0">{{ adjustError }}</p>
        </section>

        <!-- 每天花费 -->
        <section id="cost" class="ios-card full">
          <div class="ios-card__header"><span>📊 每天花费</span><span class="ios-muted">费用估算</span></div>
          <div class="table-wrap">
            <table class="cost-table">
              <thead>
                <tr>
                  <th>项目</th>
                  <th v-for="item in dailyCosts" :key="item.day">第{{ item.day }}天</th>
                </tr>
              </thead>
              <tbody>
                <tr><td>门票</td><td v-for="item in dailyCosts" :key="item.day">¥{{ item.ticket }}</td></tr>
                <tr><td>餐饮</td><td v-for="item in dailyCosts" :key="item.day">¥{{ item.meals }}</td></tr>
                <tr><td>交通</td><td v-for="item in dailyCosts" :key="item.day">¥{{ item.transport }}</td></tr>
                <tr><td>住宿</td><td v-for="item in dailyCosts" :key="item.day">¥{{ item.hotel }}</td></tr>
                <tr class="row-total"><td>当日合计</td><td v-for="item in dailyCosts" :key="item.day">¥{{ item.total }}</td></tr>
              </tbody>
            </table>
          </div>
          <p class="table-note">费用为估算，实际以预订为准。</p>
        </section>

        <!-- 重点景点明细 -->
        <section id="highlights" class="ios-card full">
          <div class="ios-card__header"><span>🏞️ 重点景点</span></div>
          <div class="highlight-grid">
            <article v-for="item in highlights" :key="item.day" class="highlight-card">
              <div class="highlight-photo" :style="{ background: item.gradient }">
                <img v-if="item.photo" :src="item.photo" :alt="item.name" class="highlight-img" @error="hideImage" />
                <span v-else class="photo-emoji">{{ item.emoji }}</span>
                <span class="photo-day">第{{ item.day }}天</span>
              </div>
              <div class="highlight-body">
                <h4>{{ item.name }}</h4>
                <div class="highlight-meta">
                  <span>{{ item.categoryLabel }}</span>
                  <span v-if="item.rating">⭐ {{ item.rating }}</span>
                  <span>¥{{ item.ticket }}</span>
                </div>
                <p class="highlight-address">📍 {{ item.address }}</p>
                <p class="highlight-desc">{{ item.description }}</p>
              </div>
            </article>
          </div>
        </section>

        <!-- 每日行程 -->
        <section id="days" class="ios-card full">
          <div class="ios-card__header"><span>📅 每日行程</span><span class="ios-muted">{{ trip.itinerary.days.length }} 天</span></div>
          <DayPlanCard
            v-for="day in trip.itinerary.days"
            :key="day.day"
            :day="day"
            :hotel-name="hotelName"
            :hotel-level="hotelLevel"
            :local-transport-per-day="localTransportPerDay"
            :total-days="trip.itinerary.days.length"
          />
        </section>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { searchGuides } from '../api/guides'
import { toApiError } from '../api/client'
import { getTrip, reviseTripStream } from '../api/trip'
import AgentStreamPanel from '../components/AgentStreamPanel.vue'
import AmapTripMap, { type MapPoint } from '../components/AmapTripMap.vue'
import CheckList from '../components/CheckList.vue'
import CostPanel from '../components/CostPanel.vue'
import DayPlanCard from '../components/DayPlanCard.vue'
import GuideEvidence from '../components/GuideEvidence.vue'
import RevisionDiffCard from '../components/RevisionDiffCard.vue'
import SideNav from '../components/SideNav.vue'
import ViolationBanner from '../components/ViolationBanner.vue'
import WeatherPanel from '../components/WeatherPanel.vue'
import type { AgentTraceStep, DayPlan, GuideHit, Spot, TripDetail } from '../types'

const props = defineProps<{ id: string }>()
const router = useRouter()
const trip = ref<TripDetail | null>(null)
const guides = ref<GuideHit[]>([])
const loading = ref(true)
const error = ref('')
const revising = ref(false)
const reviseSteps = ref<AgentTraceStep[]>([])
const adjustEngine = ref<'hybrid' | 'agent'>('hybrid')
let reviseController: AbortController | null = null
const savedMessage = ref('')
const adjustScope = ref('全部行程')
const adjustNote = ref('')
const adjustError = ref('')
const agentTrace = computed<AgentTraceStep[]>(() => trip.value?.agent_trace ?? [])
const toolCallCount = computed(() => agentTrace.value.filter((step) => step.node === 'tool').length)

const breakdown = computed(() => trip.value?.itinerary.budget_breakdown)
const hotelName = computed(() => breakdown.value?.hotel_name || undefined)
const hotelLevel = computed(() => breakdown.value?.hotel_level || trip.value?.request.hotel_level || '舒适型')
const totalSpots = computed(() => trip.value?.itinerary.days.reduce((sum, day) => sum + day.spots.filter((spot) => spot.category !== 'food').length, 0) ?? 0)
const foodCount = computed(() => trip.value?.itinerary.days.reduce((sum, day) => sum + day.spots.filter((spot) => spot.category === 'food').length, 0) ?? 0)
const ticketTotal = computed(() =>
  trip.value?.itinerary.days.reduce((sum, day) => sum + day.spots.filter((spot) => spot.category !== 'food').reduce((s, spot) => s + (spot.ticket_cny || 0), 0), 0) ?? 0,
)
const totalCost = computed(() => breakdown.value?.total ?? ticketTotal.value)
const passedChecks = computed(() => trip.value?.checks.filter((item) => item.ok).length ?? 0)
const statusClass = computed(() => {
  const status = trip.value?.status ?? ''
  if (status === 'success') return 'status-pill--success'
  if (status === 'partial') return 'status-pill--partial'
  return 'status-pill--error'
})
const statusLabel = computed(() => {
  const map: Record<string, string> = { success: '可行', partial: '部分可行', error: '失败', honest_fail: '诚实拒绝' }
  return map[trip.value?.status ?? ''] ?? trip.value?.status ?? ''
})
const dateRange = computed(() => {
  if (!trip.value) return '待定'
  const start = trip.value.request.dates
  if (!start) return `${trip.value.request.days} 天（未指定日期）`
  const date = new Date(start)
  if (Number.isNaN(date.getTime())) return start
  const end = new Date(date.getTime() + (trip.value.request.days - 1) * 86400000)
  const fmt = (value: Date) => `${value.getMonth() + 1}月${value.getDate()}日`
  return `${fmt(date)}–${fmt(end)}（${trip.value.request.days} 天）`
})
const summary = computed(() => {
  if (!trip.value) return ''
  const interests = trip.value.request.interests.join('、') || '城市漫游'
  return `${trip.value.request.city} ${trip.value.request.days} 天行程，共 ${totalSpots.value} 个景点，偏好「${interests}」；` +
    `预估总费用 ¥${totalCost.value}（含酒店/餐饮/交通/门票）。` +
    (foodCount.value ? `含 ${foodCount.value} 个美食推荐，见「餐饮建议」。` : '')
})
const tips = computed(() => {
  if (!trip.value) return []
  const result: string[] = []
  const constraints = trip.value.request.constraints.map((item) => item.text).filter(Boolean)
  if (constraints.length) result.push(`已记录偏好：${constraints.slice(0, 3).join('、')}`)
  result.push(`预算 ¥${trip.value.request.budget_cny ?? '未设置'}，当前估算总费用 ¥${totalCost.value}。`)
  if (hotelName.value) result.push(`住宿：${hotelName.value}（${hotelLevel.value}${breakdown.value?.hotel_rating ? `，⭐${breakdown.value.hotel_rating}` : ''}）`)
  if (foodCount.value) result.push(`美食推荐 ${foodCount.value} 个，见「餐饮建议」。`)
  result.push('出发前查看天气，热门展馆建议提前预约。')
  return result
})
const mapPoints = computed<MapPoint[]>(() => {
  const points: MapPoint[] = []
  for (const day of trip.value?.itinerary.days ?? []) {
    for (const spot of day.spots) {
      if (spot.category === 'food') continue
      points.push({ key: `${day.day}-${spot.poi_id}`, day: day.day, name: spot.name, lat: spot.lat, lon: spot.lon, rating: spot.rating, photo: spot.photo })
    }
  }
  return points
})
const intercityCost = computed(() => breakdown.value?.intercity_transport ?? 0)
const localTransportPerDay = computed(() => {
  const days = trip.value?.request.days || 1
  return Math.round((breakdown.value?.local_transport ?? 0) / Math.max(days, 1))
})
const dailyCosts = computed(() => {
  const days = trip.value?.itinerary.days ?? []
  const b = breakdown.value
  if (!b || days.length === 0) return []
  const mealPerDay = Math.round(b.meals / days.length)
  const transportPerDay = Math.round(b.local_transport / days.length)
  const hotelPerNight = b.hotel_nights > 0 ? Math.round(b.hotel / b.hotel_nights) : 0
  return days.map((day: DayPlan, index: number) => {
    const ticket = day.spots.reduce((sum, spot) => sum + (spot.ticket_cny || 0), 0)
    const hotel = index < b.hotel_nights ? hotelPerNight : 0
    const transport = transportPerDay + (index === 0 ? b.intercity_transport : 0)
    return { day: day.day, ticket, meals: mealPerDay, transport, hotel, total: ticket + mealPerDay + transport + hotel }
  })
})
const CATEGORY_INFO: Record<string, { label: string; emoji: string; gradient: string }> = {
  attraction: { label: '景点', emoji: '🏛️', gradient: 'linear-gradient(135deg,#a99bf1,#7c68dd)' },
  museum: { label: '博物馆', emoji: '🏺', gradient: 'linear-gradient(135deg,#b3a3f2,#8a6fe0)' },
  park: { label: '公园', emoji: '🌳', gradient: 'linear-gradient(135deg,#8fd9b6,#4cb98a)' },
  food: { label: '美食', emoji: '🍜', gradient: 'linear-gradient(135deg,#f3b47c,#e08a4e)' },
  art: { label: '艺术', emoji: '🎨', gradient: 'linear-gradient(135deg,#e8a3c8,#c46b9f)' },
  night: { label: '夜景', emoji: '🌃', gradient: 'linear-gradient(135deg,#7b83e0,#4b4f9e)' },
}
function categoryInfo(category?: string) {
  return CATEGORY_INFO[category ?? ''] ?? CATEGORY_INFO.attraction
}
function highlightForDay(day: DayPlan) {
  const candidates = day.spots.filter((spot) => spot.category !== 'food')
  const withPhoto = candidates.filter((spot) => spot.photo)
  const pool = withPhoto.length ? withPhoto : candidates
  const spot: Spot | undefined = [...pool].sort((a, b) => (b.rating || 0) - (a.rating || 0))[0]
  if (!spot) return null
  const info = categoryInfo(spot.category)
  return {
    day: day.day,
    name: spot.name,
    address: spot.address || '地址待补充',
    rating: spot.rating,
    ticket: spot.ticket_cny,
    photo: spot.photo || '',
    categoryLabel: info.label,
    emoji: info.emoji,
    gradient: info.gradient,
    description: `${info.label}类点位，建议游玩 ${spot.duration_min || 90} 分钟；${spot.tags?.length ? `标签：${spot.tags.slice(0, 3).join('、')}` : '适合作为当天的主要停留点'}。`,
  }
}
const highlights = computed<NonNullable<ReturnType<typeof highlightForDay>>[]>(() =>
  (trip.value?.itinerary.days ?? [])
    .map(highlightForDay)
    .filter((item): item is NonNullable<ReturnType<typeof highlightForDay>> => Boolean(item)),
)

function formatTime(value?: string): string {
  if (!value) return '未记录'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString()
}

function saveTrip() {
  if (!trip.value) return
  localStorage.setItem('last_trip_id', String(trip.value.id))
  savedMessage.value = `已自动保存（行程 #${trip.value.id}）`
}

function printPdf() {
  window.print()
}

function hideImage(event: Event) {
  const image = event.target as HTMLImageElement
  image.style.display = 'none'
  const parent = image.parentElement
  if (parent) {
    const fallback = document.createElement('span')
    fallback.className = 'photo-emoji'
    fallback.textContent = '🏞️'
    parent.appendChild(fallback)
  }
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    trip.value = await getTrip(props.id)
    localStorage.setItem('last_trip_id', String(trip.value.id))
    const city = trip.value.request?.city
    if (city) {
      try {
        guides.value = (await searchGuides(city, city)).hits ?? []
      } catch {
        guides.value = []
      }
    }
  } catch (err) {
    error.value = toApiError(err).message
  } finally {
    loading.value = false
  }
}

const TOOL_LABELS: Record<string, string> = {
  search_pois: '搜索景点',
  get_weather: '查询天气',
  search_guides: '检索攻略',
  get_hotels: '查询酒店',
  optimize_schedule: 'CP-SAT 求解排程',
  submit_itinerary: '提交校验',
  preflight: '请求预检',
  mcp_pool: '动态挂载 MCP',
  context: '上下文压缩',
  llm: '模型规划',
}

function toolLabel(name: string): string {
  if (TOOL_LABELS[name]) return TOOL_LABELS[name]
  if (name.startsWith('mcp__')) {
    const parts = name.split('__')
    return `MCP:${parts[1] || 'ext'}/${parts[2] || name}`
  }
  return name
}

function traceTitle(step: AgentTraceStep): string {
  if (step.node === 'preflight') return '请求预检护栏'
  if (step.node === 'mcp_discover') return '动态发现 MCP 工具'
  if (step.node === 'context_trim') return '上下文窗口压缩'
  if (step.node === 'plan') {
    const calls = (step.detail?.tool_calls as string[] | undefined) ?? []
    return calls.length ? `决定调用：${calls.map(toolLabel).join('、')}` : '模型规划'
  }
  if (step.node === 'tool') return toolLabel(step.tool)
  if (step.node === 'guardrail') return '自动补全与去重'
  if (step.node === 'max_steps') return '达到最大步数'
  if (step.node === 'error') return '执行失败'
  return step.node
}

function traceDetail(step: AgentTraceStep): string {
  const detail = (step.detail ?? {}) as Record<string, any>
  if (step.node === 'preflight') return String(detail.message || '预检未通过')
  if (step.node === 'mcp_discover') {
    const tools = (detail.tools as string[] | undefined) ?? []
    return `已挂载 ${tools.length} 个 MCP 工具：${tools.join('、')}`
  }
  if (step.node === 'context_trim') {
    return `折叠 ${detail.compressed_count ?? 0} 条早期观察（${detail.chars_before} → ${detail.chars_after} 字符）`
  }
  if (step.node === 'plan') {
    const calls = (detail.tool_calls as string[] | undefined) ?? []
    return calls.length ? `工具：${calls.length} 个` : '继续规划'
  }
  if (step.tool === 'search_pois') {
    const names = (detail.names as string[] | undefined) ?? []
    return `「${detail.keyword || '全部'}」返回 ${detail.count ?? 0} 个点位${names.length ? `：${names.slice(0, 3).join('、')}` : ''}`
  }
  if (step.tool === 'get_weather') return `${detail.city || ''} 未来 ${detail.days ?? 0} 天天气`
  if (step.tool === 'get_hotels') {
    const hotels = (detail.hotels as string[] | undefined) ?? []
    return `${detail.level || ''} · ${hotels.slice(0, 3).join(' / ') || '暂无酒店'}`
  }
  if (step.tool === 'search_guides') return `检索「${detail.query || ''}」· ${detail.count ?? 0} 条攻略`
  if (step.tool === 'optimize_schedule') {
    if (step.ok) {
      return `CP-SAT 求解 ${detail.solve_ms ?? 0}ms（出发 ${detail.earliest_start || '09:00'}）· 硬校验 ${detail.checks_passed ?? 0}/${detail.checks_total ?? 8}`
    }
    const diag = (detail.diagnosis as { message?: string } | undefined)?.message
    return diag || '求解冲突，等待 Agent 松弛约束'
  }
  if (step.tool === 'submit_itinerary') {
    if (detail.ok || step.ok) return detail.use_solved ? '使用 CP-SAT 求解结果直接提交，8 类硬校验全通过' : '8 类硬校验全部通过'
    const violations = (detail.violations as Array<{ check?: string; detail?: string }> | undefined) ?? []
    return violations.length
      ? `待修复：${violations.map((item) => item.detail || item.check).slice(0, 2).join('；')}`
      : '校验未通过，继续修复'
  }
  if (step.tool.startsWith('mcp__')) {
    return step.ok ? `外部 MCP 工具 ${detail.tool || ''} 调用成功` : `降级处理：${detail.error || 'MCP 不可用'}`
  }
  if (step.node === 'max_steps') return '达到最大步数，返回最后一次可用行程'
  if (step.node === 'guardrail') {
    const filled = (detail.filled_days as number[] | undefined) ?? []
    const removed = (detail.removed_duplicates as Array<{ name?: string }> | undefined) ?? []
    const parts = []
    if (filled.length) parts.push(`补回未修改的第 ${filled.join('、')} 天`)
    if (removed.length) parts.push(`去除重复点位 ${removed.map((item) => item.name).filter(Boolean).join('、')}`)
    return parts.join('；') || '自动修正后重新校验'
  }
  if (step.node === 'error') return String(detail.error || '执行异常')
  return step.error_type || '完成'
}

function cancelRevise() {
  reviseController?.abort()
}

async function revise() {
  if (!trip.value) return
  const instruction = adjustNote.value.trim()
  if (!instruction) {
    adjustError.value = '请填写调整要求，例如：第 1 天别太早起'
    return
  }
  revising.value = true
  reviseSteps.value = []
  adjustError.value = ''
  try {
    reviseController = new AbortController()
    const response = await reviseTripStream(trip.value.id, instruction, adjustScope.value, adjustEngine.value, {
      signal: reviseController.signal,
      onStep: (step) => {
        reviseSteps.value = [...reviseSteps.value, step]
      },
    })
    if (response.trip_id) {
      localStorage.setItem('last_trip_id', String(response.trip_id))
      router.push(`/result/${response.trip_id}`)
      window.scrollTo({ top: 0, behavior: 'smooth' })
    } else {
      adjustError.value = 'Agent 未返回新行程'
    }
  } catch (err) {
    if ((err as { name?: string })?.name === 'AbortError') {
      adjustError.value = '已取消本次修订'
    } else {
      adjustError.value = toApiError(err).message
    }
  } finally {
    reviseController = null
    revising.value = false
  }
}

watch(
  () => props.id,
  (nextId, prevId) => {
    if (nextId && nextId !== prevId) {
      adjustNote.value = ''
      adjustError.value = ''
      savedMessage.value = ''
      adjustScope.value = '全部行程'
      load()
    }
  },
)

onMounted(load)
</script>

<style scoped>
.result-shell { display: grid; grid-template-columns: 212px minmax(0, 1fr); gap: 16px; align-items: start; }
.result-main { min-width: 0; }
.result-grid { display: grid; grid-template-columns: repeat(12, minmax(0, 1fr)); gap: 14px; }
.plan-card { grid-column: span 7; }
.budget-card { grid-column: span 5; }
.map-card { grid-column: span 7; }
.weather-card { grid-column: span 5; }
.full { grid-column: 1 / -1; }
.side-placeholder { height: 360px; border-radius: 16px; background: rgba(255, 255, 255, 0.55); }
.skeleton { background: linear-gradient(100deg, #fbfaff 25%, #eee9ff 50%, #fbfaff 75%); background-size: 300% 100%; animation: shimmer 1.4s ease infinite; }
@keyframes shimmer { 0% { background-position: 100% 0; } 100% { background-position: 0 0; } }
.error-card { max-width: 520px; margin: 40px auto; text-align: center; }
.plan-meta { display: flex; flex-wrap: wrap; gap: 10px 26px; padding-bottom: 12px; margin-bottom: 10px; border-bottom: 1px dashed #efeaff; }
.meta-item { display: flex; flex-direction: column; gap: 3px; }
.meta-item span { font-size: 11px; color: var(--ios-subtext); }
.meta-item strong { font-size: 14px; color: var(--violet-900); font-weight: 600; }
.plan-summary { margin: 0 0 12px; font-size: 13px; line-height: 1.8; color: #4b4563; }
.tips-box { background: #faf9ff; border: 1px solid #f0ecff; border-radius: 10px; padding: 10px 14px; }
.tips-box h4 { margin: 0 0 6px; font-size: 13px; color: var(--violet-700); }
.tips-box ul { margin: 0; padding-left: 18px; }
.tips-box li { font-size: 12px; line-height: 1.7; color: #5f5878; }
.checks { margin-top: 10px; border-top: 1px dashed #efeaff; padding-top: 8px; }
.checks summary { font-size: 12px; color: var(--violet-700); cursor: pointer; }
.checks :deep(.check-list) { margin-top: 8px; }
.adjust-grid { display: flex; align-items: flex-end; gap: 12px; }
.adjust-grid > div { flex: 1; max-width: 260px; }
.adjust-btn { height: 38px; }
.adjust-hint { margin: 8px 0 0; font-size: 11px; line-height: 1.6; color: #9a92b5; }
.agent-timeline { display: grid; gap: 8px; }
.agent-step { display: flex; gap: 10px; }
.agent-step__dot {
  width: 24px; height: 24px; flex: 0 0 24px; border-radius: 50%;
  background: #f0ecff; color: var(--violet-700); font-size: 11px; font-weight: 700;
  display: grid; place-items: center; margin-top: 2px;
}
.agent-step--fail .agent-step__dot { background: #fff3e2; color: #a86816; }
.agent-step__body { flex: 1; padding: 0 0 10px; border-bottom: 1px dashed #f0ecff; }
.agent-step:last-child .agent-step__body { border-bottom: none; padding-bottom: 0; }
.agent-step__head { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.agent-step__head strong { font-size: 13px; color: var(--violet-900); }
.agent-step__body p { margin: 3px 0 0; font-size: 12px; line-height: 1.6; color: #7c7497; }
.table-wrap { overflow-x: auto; }
.cost-table { width: 100%; border-collapse: collapse; font-size: 13px; }
.cost-table th, .cost-table td { padding: 9px 12px; text-align: left; border-bottom: 1px solid #f2eeff; white-space: nowrap; }
.cost-table thead th { background: #f6f2ff; color: var(--violet-700); font-weight: 600; }
.cost-table tbody td:first-child { color: var(--ios-subtext); }
.cost-table .row-total td { font-weight: 700; color: var(--violet-900); background: #faf8ff; }
.table-note { margin: 8px 0 0; font-size: 11px; color: #9a92b5; }
.highlight-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(230px, 1fr)); gap: 12px; }
.highlight-card { border: 1px solid #f0ecff; border-radius: 12px; overflow: hidden; background: #fff; }
.highlight-photo { height: 150px; position: relative; overflow: hidden; }
.highlight-img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; }
.photo-emoji { font-size: 34px; filter: drop-shadow(0 4px 8px rgba(40, 20, 90, 0.25)); }
.photo-day { position: absolute; top: 8px; left: 8px; font-size: 11px; color: #fff; background: rgba(255, 255, 255, 0.22); border-radius: 999px; padding: 2px 8px; }
.highlight-body { padding: 10px 12px; }
.highlight-body h4 { margin: 0 0 5px; font-size: 14px; color: var(--violet-900); }
.highlight-meta { display: flex; flex-wrap: wrap; gap: 8px; font-size: 11px; color: var(--ios-subtext); }
.highlight-address { margin: 6px 0 0; font-size: 11px; color: #7c7497; }
.highlight-desc { margin: 4px 0 0; font-size: 11px; line-height: 1.6; color: #9a92b5; }
@media (max-width: 1080px) {
  .result-shell { grid-template-columns: 1fr; }
  .result-grid { grid-template-columns: 1fr; }
  .plan-card, .budget-card, .map-card, .weather-card, .full { grid-column: auto; }
}
@media (max-width: 640px) {
  .adjust-grid { flex-direction: column; align-items: stretch; }
  .adjust-grid > div { max-width: none; }
}
</style>


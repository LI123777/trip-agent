<template>
  <section class="home-page">
    <!-- Editorial Hero -->
    <header class="hero">
      <div class="hero-kicker">
        <span class="hero-kicker__dot" aria-hidden="true"></span>
        <span>Neuro-Symbolic Travel Planner · CP-SAT × RAG</span>
      </div>
      <h1 class="hero-title">规划你的下一段<br />真正可执行的旅程</h1>
      <p class="hero-sub">
        选定目的地、预算与旅行节奏，由大语言模型、混合攻略检索与运筹求解器协同生成不绕路、不超预算的完整日程。
      </p>

      <div class="popular-cities" role="group" aria-label="热门城市快速选择">
        <span class="popular-label">热门目的地</span>
        <div class="popular-list">
          <button
            v-for="item in popularCities"
            :key="item"
            type="button"
            class="popular-chip"
            :class="{ 'popular-chip--active': city === item }"
            @click="selectCity(item)"
          >
            {{ item }}
          </button>
        </div>
      </div>
    </header>

    <!-- Main Planning Workspace -->
    <div class="planner-stack">
      <!-- 01 · 目的地与日期（氛围画框聚焦模块） -->
      <div class="atmosphere-frame">
        <div class="atmosphere-frame__inner">
          <div class="ios-card__header">
            <div class="card-head__left">
              <span class="card-head__eyebrow">01 · Destination & Dates</span>
              <h2 class="card-head__title">目的地与出行日期</h2>
            </div>
            <span class="status-pill tabular-nums">{{ dayCount }} 天行程</span>
          </div>

          <div class="form-grid form-grid--4">
            <div>
              <label class="ios-label">省份 / 直辖市</label>
              <select v-model="province" class="ios-select" @change="onProvinceChange">
                <option value="">请先选择省份</option>
                <option v-for="name in provinceNames" :key="name" :value="name">{{ name }}</option>
              </select>
            </div>
            <div>
              <label class="ios-label">城市</label>
              <select v-if="province" v-model="city" class="ios-select" @change="onCityChange">
                <option value="" disabled>请选择城市</option>
                <option v-for="item in citiesOfProvince" :key="item" :value="item">{{ item }}</option>
              </select>
              <div v-else class="city-placeholder">请先选择省份</div>
              <p v-if="province && city && !isLocalCity" class="city-hint">该城市首次使用，加载可能需要几秒。</p>
            </div>
            <div>
              <label class="ios-label">开始日期</label>
              <input v-model="startDate" type="date" class="ios-input tabular-nums" />
            </div>
            <div>
              <label class="ios-label">结束日期</label>
              <input v-model="endDate" type="date" class="ios-input tabular-nums" />
            </div>
          </div>
        </div>
      </div>

      <!-- 02 · 偏好、预算与住宿 -->
      <div class="ios-card">
        <div class="ios-card__header">
          <div class="card-head__left">
            <span class="card-head__eyebrow">02 · Preferences & Stay</span>
            <h2 class="card-head__title">预算、引擎与旅行偏好</h2>
          </div>
          <span class="ios-muted tabular-nums">{{ hotelLevel }} · {{ travelers }} 人同行</span>
        </div>

        <div class="form-grid form-grid--3">
          <div>
            <label class="ios-label">预算（元）</label>
            <input v-model.number="budget" type="number" min="0" step="100" class="ios-input tabular-nums" />
          </div>
          <div>
            <label class="ios-label">同行人</label>
            <select v-model="group" class="ios-select">
              <option value="">无特殊</option>
              <option value="情侣">情侣</option>
              <option value="带老人">带老人</option>
              <option value="亲子">亲子</option>
            </select>
          </div>
          <div>
            <label class="ios-label">生成引擎</label>
            <select v-model="engine" class="ios-select">
              <option value="g3">快速规划（CP-SAT，免费）</option>
              <option value="hybrid">智能协同（Agent + CP-SAT，推荐）</option>
              <option value="langgraph">LangGraph 状态图（StateGraph + CP-SAT）</option>
              <option value="agent">Agent 模式（纯 ReAct 工具调用）</option>
              <option value="g2">精细规划（状态机）</option>
            </select>
          </div>
        </div>

        <div class="form-grid form-grid--3 form-row-gap">
          <div>
            <label class="ios-label">出发城市（用于估算路费）</label>
            <select v-model="originCity" class="ios-select">
              <option value="">不计算路费</option>
              <option v-for="item in allCities" :key="item" :value="item">{{ item }}</option>
            </select>
          </div>
          <div>
            <label class="ios-label">同行人数</label>
            <input v-model.number="travelers" type="number" min="1" max="20" class="ios-input tabular-nums" />
          </div>
          <div>
            <label class="ios-label">酒店档次</label>
            <select v-model="hotelLevel" class="ios-select">
              <option value="经济型">经济型（约 ¥220/晚起）</option>
              <option value="舒适型">舒适型（约 ¥450/晚起）</option>
              <option value="豪华型">豪华型（约 ¥900/晚起）</option>
            </select>
          </div>
        </div>

        <div class="card-divider"></div>

        <div class="chip-block">
          <label class="ios-label">选择酒店</label>
          <HotelPicker
            v-if="city"
            v-model="hotelName"
            :city="city"
            :level="hotelLevel"
            :nights="Math.max(dayCount - 1, 0)"
            :travelers="Math.max(travelers, 1)"
          />
          <div v-else class="empty-inline">请先选择目的地城市，再挑选对应档次酒店。</div>
        </div>

        <div class="chip-block">
          <label class="ios-label">旅行偏好</label>
          <div class="ios-chips">
            <button
              v-for="item in interestOptions"
              :key="item"
              type="button"
              :class="['ios-chip', { 'ios-chip--active': interests.includes(item) }]"
              @click="toggle(interests, item)"
            >
              {{ item }}
            </button>
          </div>
        </div>

        <div class="chip-block">
          <label class="ios-label">额外要求</label>
          <div class="ios-chips">
            <button
              v-for="item in constraintOptions"
              :key="item"
              type="button"
              :class="['ios-chip', { 'ios-chip--active': constraints.includes(item) }]"
              @click="toggle(constraints, item)"
            >
              {{ item }}
            </button>
          </div>
        </div>
      </div>

      <!-- 03 · 截图导入与补充说明（左右均衡两栏） -->
      <div class="ios-card">
        <div class="ios-card__header">
          <div class="card-head__left">
            <span class="card-head__eyebrow">03 · Multimodal & Notes</span>
            <h2 class="card-head__title">聊天截图导入与补充说明</h2>
          </div>
          <span class="ios-muted">可选增强输入</span>
        </div>

        <div class="assist-grid">
          <div class="upload-zone">
            <div class="upload-zone__icon" aria-hidden="true">
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
                <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
                <polyline points="17 8 12 3 7 8" />
                <line x1="12" y1="3" x2="12" y2="15" />
              </svg>
            </div>
            <div class="upload-zone__copy">
              <strong>上传聊天截图自动填表</strong>
              <p>支持 PNG / JPG / WebP，自动识别城市、天数、预算与偏好。</p>
            </div>
            <label class="ios-btn ios-btn--ghost ios-btn--sm file-btn">
              {{ visionLoading ? '识别中…' : '选择截图文件' }}
              <input type="file" accept="image/png,image/jpeg,image/webp" :disabled="visionLoading" @change="onScreenshot" />
            </label>
            <p v-if="visionMessage" class="upload-zone__msg">{{ visionMessage }}</p>
          </div>

          <div class="notes-zone">
            <label class="ios-label">补充说明（每行一条软约束）</label>
            <textarea
              v-model="notes"
              class="ios-textarea notes-textarea"
              rows="5"
              placeholder="例如：不想太早起床&#10;第三天想留半天在咖啡馆休息&#10;尽量避开周一闭馆的博物馆"
            />
          </div>
        </div>
      </div>

      <!-- Focused CTA Area -->
      <div class="submit-area">
        <button
          type="button"
          class="ios-btn ios-btn--primary ios-btn--lg submit-btn"
          :disabled="loading || visionLoading"
          @click="submit"
        >
          {{ loading ? '正在生成行程…' : '开始规划行程' }}
        </button>
        <p class="submit-caption">
          当前选择：{{ city || '待选城市' }} · {{ dayCount }} 天 · 预算 ¥{{ budget || 0 }} · {{ engineShortLabel }}
        </p>
        <p v-if="error" class="error-text">{{ error }}</p>
      </div>
    </div>

    <!-- 3-Column Editorial Highlights (echoing Fig 1 3-col editorial rhythm) -->
    <section class="pillars-section" aria-label="核心能力">
      <div class="pillars-head">
        <span class="eyebrow">Architecture Highlights</span>
        <h2>更少返工，更高可行性的行程引擎</h2>
      </div>
      <div class="pillars-grid">
        <article class="pillar-item">
          <span class="pillar-num">01</span>
          <h3>CP-SAT 精确求解排程</h3>
          <p>联合优化开放时间、地理通勤距离、景点时长与总预算，每次产出均经过 8 类确定性硬约束校验。</p>
        </article>
        <article class="pillar-item">
          <span class="pillar-num">02</span>
          <h3>混合 RAG 攻略溯源</h3>
          <p>结合城市级查询改写、BM25 与语义重排缓存，自动匹配当地真实避坑提示与可溯源攻略引用。</p>
        </article>
        <article class="pillar-item">
          <span class="pillar-num">03</span>
          <h3>流式多轮修订与 Diff</h3>
          <p>支持按天局部锁定与自然语言指令修订，实时展示 Agent 决策轨迹并生成版本链与费用变化对比。</p>
        </article>
      </div>
    </section>

    <!-- Loading & Streaming Overlay -->
    <div v-if="loading" class="loading-mask">
      <div v-if="isStreamEngine" class="stream-modal">
        <AgentStreamPanel
          :title="engine === 'langgraph' ? 'LangGraph 状态图协同规划中（StateGraph + CP-SAT）…' : engine === 'hybrid' ? '智能协同规划中（Agent + CP-SAT）…' : 'Agent 自主规划中…'"
          :steps="streamSteps"
          cancelable
          @cancel="cancelStream"
        />
      </div>
      <div v-else class="loading-card">
        <span class="loading-spinner"></span>
        <div class="loading-title">正在为你规划行程…</div>
        <p class="ios-muted">正在求解景点排程、酒店住宿与预算明细，请稍候。</p>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { fetchCities } from '../api/cities'
import { toApiError } from '../api/client'
import { generateTrip, generateTripStream, type Engine } from '../api/trip'
import { uploadVision } from '../api/vision'
import AgentStreamPanel from '../components/AgentStreamPanel.vue'
import HotelPicker from '../components/HotelPicker.vue'
import type { AgentTraceStep, Constraint, TravelRequest } from '../types'

const router = useRouter()
const interestOptions = ['历史', '自然', '美食', '艺术', '夜景', '亲子']
const constraintOptions = ['不早起', '带老人', '亲子', '雨天备选', '预算优先', '不爬山', '每天最多3个景点']
const popularCities = ['北京', '成都', '西安', '杭州', '青岛', '厦门', '长沙', '大理', '重庆', '上海']

const provinces = ref<Record<string, string[]>>({})
const province = ref('')
const city = ref('')
const localCities = ref<Set<string>>(new Set())
const localTotal = ref(0)
const provinceNames = computed(() => Object.keys(provinces.value))
const citiesOfProvince = computed(() => (province.value ? provinces.value[province.value] ?? [] : []))
const originCity = ref('')
const travelers = ref(2)
const hotelLevel = ref<'经济型' | '舒适型' | '豪华型'>('舒适型')
const hotelName = ref('')
const allCities = computed(() => Object.values(provinces.value).flat())
const isLocalCity = computed(() => localCities.value.has(city.value))
const today = new Date()
const startDate = ref(formatDate(new Date(today.getTime() + 2 * 86400000)))
const endDate = ref(formatDate(new Date(today.getTime() + 4 * 86400000)))
const budget = ref<number>(5000)
const group = ref('')
const engine = ref<Engine>('g3')
const interests = ref<string[]>(['历史', '美食'])
const constraints = ref<string[]>(['不早起'])
const notes = ref('')
const loading = ref(false)
const streamSteps = ref<AgentTraceStep[]>([])
const isStreamEngine = computed(() => engine.value === 'agent' || engine.value === 'hybrid' || engine.value === 'langgraph')
let streamController: AbortController | null = null
const visionLoading = ref(false)
const visionMessage = ref('')
const error = ref('')

const engineShortLabel = computed(() => {
  const map: Partial<Record<Engine, string>> = {
    g3: 'CP-SAT 快速规划',
    hybrid: 'Agent + CP-SAT 智能协同',
    langgraph: 'LangGraph StateGraph 协同',
    agent: '纯 ReAct Agent',
    g2: '状态机精细规划',
    g2c: '状态机 + CP-SAT',
  }
  return map[engine.value] ?? engine.value
})

function formatDate(date: Date): string {
  const y = date.getFullYear()
  const m = String(date.getMonth() + 1).padStart(2, '0')
  const d = String(date.getDate()).padStart(2, '0')
  return `${y}-${m}-${d}`
}

const dayCount = computed(() => {
  const start = new Date(startDate.value)
  const end = new Date(endDate.value)
  const diff = end.getTime() - start.getTime()
  return Number.isNaN(diff) ? 0 : Math.max(Math.floor(diff / 86400000) + 1, 0)
})

function toggle(list: string[], value: string) {
  const index = list.indexOf(value)
  if (index >= 0) list.splice(index, 1)
  else list.push(value)
}

function buildRequest(): TravelRequest {
  const parsedConstraints: Constraint[] = [
    ...constraints.value.map((text) => ({ text, kind: 'soft' as const })),
    ...notes.value.split('\n').map((text) => text.trim()).filter(Boolean).map((text) => ({ text, kind: 'soft' as const })),
  ]
  return {
    city: city.value,
    days: Math.max(dayCount.value, 1),
    budget_cny: budget.value || null,
    interests: [...interests.value],
    constraints: parsedConstraints,
    dates: startDate.value || null,
    group: group.value || null,
    origin_city: originCity.value || null,
    travelers: Math.max(travelers.value || 1, 1),
    hotel_level: hotelLevel.value,
    hotel_name: hotelName.value || null,
  }
}

function syncProvinceForCity(name: string) {
  const matched = Object.keys(provinces.value).find((provinceName) => provinces.value[provinceName].includes(name))
  if (matched && matched !== province.value) province.value = matched
}

function onProvinceChange() {
  city.value = ''
  hotelName.value = ''
}

function onCityChange() {
  if (!city.value) return
  syncProvinceForCity(city.value)
  hotelName.value = ''
}

function selectCity(name: string) {
  city.value = name
  syncProvinceForCity(name)
  hotelName.value = ''
}

watch([city, hotelLevel], () => {
  hotelName.value = ''
})

async function onScreenshot(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  visionLoading.value = true
  error.value = ''
  visionMessage.value = ''
  try {
    const result = await uploadVision(file)
    if (result.request) {
      city.value = result.request.city || city.value
      syncProvinceForCity(city.value)
      budget.value = result.request.budget_cny ?? budget.value
      if (result.request.interests?.length) interests.value = result.request.interests.filter((item) => interestOptions.includes(item))
      if (result.request.constraints?.length) {
        constraints.value = result.request.constraints.map((item) => item.text).filter((text) => constraintOptions.includes(text))
      }
      const start = result.request.dates
      if (start) {
        startDate.value = start
        const date = new Date(start)
        if (!Number.isNaN(date.getTime())) endDate.value = formatDate(new Date(date.getTime() + Math.max(result.request.days - 1, 0) * 86400000))
      } else if (result.request.days) {
        const base = new Date(startDate.value)
        endDate.value = formatDate(new Date(base.getTime() + Math.max(result.request.days - 1, 0) * 86400000))
      }
    }
    const missing = result.meta?.required_missing ?? result.meta?.missing ?? []
    visionMessage.value = result.meta?.need_clarification
      ? `截图信息不完整（缺：${missing.join('、') || '城市/天数/预算'}），已尽量填入，请手动补充。`
      : `已从截图导入：${result.request?.city ?? ''} · ${result.request?.days ?? dayCount.value} 天`
  } catch (err) {
    error.value = toApiError(err).message
  } finally {
    visionLoading.value = false
    input.value = ''
  }
}

function cancelStream() {
  streamController?.abort()
}

async function submit() {
  error.value = ''
  if (!province.value) {
    error.value = '请先选择目的地省份'
    return
  }
  if (!city.value) {
    error.value = '请选择目的地城市'
    return
  }
  if (dayCount.value < 1) {
    error.value = '结束日期需要晚于或等于开始日期'
    return
  }
  if (!budget.value || budget.value <= 0) {
    error.value = '请填写大于 0 的预算'
    return
  }
  loading.value = true
  streamSteps.value = []
  try {
    let response
    if (isStreamEngine.value) {
      streamController = new AbortController()
      response = await generateTripStream(buildRequest(), engine.value, {
        signal: streamController.signal,
        onStep: (step) => {
          streamSteps.value = [...streamSteps.value, step]
        },
      })
    } else {
      response = await generateTrip(buildRequest(), engine.value)
    }
    if (response.trip_id) {
      localStorage.setItem('last_trip_id', String(response.trip_id))
      router.push(`/result/${response.trip_id}`)
    } else error.value = '生成成功但未返回 trip_id'
  } catch (err) {
    if ((err as { name?: string })?.name === 'AbortError') {
      error.value = '已取消本次流式规划'
    } else {
      error.value = toApiError(err).message
    }
  } finally {
    streamController = null
    loading.value = false
  }
}

onMounted(async () => {
  try {
    const catalog = await fetchCities()
    provinces.value = catalog.provinces
    localTotal.value = catalog.local_total
    localCities.value = new Set(catalog.cities.filter((item) => item.local_data).map((item) => item.city))
    const all = Object.values(catalog.provinces).flat()
    if (city.value && !all.includes(city.value)) city.value = ''
    syncProvinceForCity(city.value)
  } catch {
    provinces.value = { 北京: ['北京'], 四川: ['成都'] }
    localCities.value = new Set(['北京', '成都'])
    localTotal.value = 2
    syncProvinceForCity(city.value)
  }
})
</script>

<style scoped>
.home-page {
  max-width: 960px;
  margin: 0 auto;
  display: flex;
  flex-direction: column;
}

/* ==========================================================================
   Editorial Hero
   ========================================================================== */
.hero {
  text-align: center;
  padding: 40px 12px 44px;
  display: flex;
  flex-direction: column;
  align-items: center;
}

.hero-kicker {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 5px 14px;
  border-radius: 999px;
  border: 1px solid var(--border-default);
  background: var(--bg-subtle);
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: var(--text-secondary);
  margin-bottom: 22px;
}

.hero-kicker__dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--color-accent);
}

.hero-title {
  margin: 0 0 18px;
  font-family: var(--font-display);
  font-size: var(--text-display);
  font-weight: var(--display-weight);
  line-height: 1.14;
  letter-spacing: var(--display-tracking);
  color: var(--text-primary);
}

.hero-sub {
  margin: 0;
  max-width: 580px;
  font-size: var(--text-body-lg);
  line-height: 1.7;
  color: var(--text-secondary);
}

.popular-cities {
  margin-top: 28px;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
}

.popular-label {
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: var(--text-muted);
}

.popular-list {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 8px;
}

.popular-chip {
  border: 1px solid var(--border-default);
  background: var(--bg-surface);
  color: var(--text-secondary);
  border-radius: 999px;
  padding: 6px 14px;
  font-size: 13px;
  font-weight: 500;
  font-family: inherit;
  cursor: pointer;
  transition: all 0.16s ease;
}

.popular-chip:hover {
  border-color: var(--border-strong);
  color: var(--text-primary);
  background: var(--bg-surface-hover);
}

.popular-chip--active {
  border-color: var(--color-primary);
  background: var(--color-primary);
  color: var(--color-on-primary);
}

/* ==========================================================================
   Main Form Stack
   ========================================================================== */
.planner-stack {
  display: grid;
  gap: 24px;
}

.form-grid {
  display: grid;
  gap: 16px;
}

.form-grid--3 {
  grid-template-columns: repeat(3, minmax(0, 1fr));
}

.form-grid--4 {
  grid-template-columns: repeat(4, minmax(0, 1fr));
}

.form-row-gap {
  margin-top: 16px;
}

.card-divider {
  height: 1px;
  background: var(--border-subtle);
  margin: 24px 0;
}

.city-placeholder {
  height: 42px;
  display: flex;
  align-items: center;
  padding: 0 14px;
  border: 1px dashed var(--border-strong);
  border-radius: var(--radius-md);
  background: var(--bg-subtle);
  color: var(--text-muted);
  font-size: 14px;
}

.city-hint {
  margin: 6px 0 0;
  font-size: 12px;
  color: var(--status-warning-text);
  line-height: 1.5;
}

.chip-block + .chip-block {
  margin-top: 20px;
}

.empty-inline {
  padding: 12px 14px;
  border-radius: var(--radius-md);
  border: 1px dashed var(--border-default);
  background: var(--bg-subtle);
  color: var(--text-muted);
  font-size: 13px;
}

/* ==========================================================================
   03 Multimodal & Notes Split
   ========================================================================== */
.assist-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1.15fr);
  gap: 20px;
  align-items: stretch;
}

.upload-zone {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  justify-content: center;
  gap: 12px;
  padding: 20px;
  border-radius: 14px;
  border: 1px dashed var(--border-strong);
  background: var(--bg-subtle);
}

.upload-zone__icon {
  width: 38px;
  height: 38px;
  border-radius: 10px;
  background: var(--bg-surface);
  border: 1px solid var(--border-default);
  color: var(--color-accent);
  display: grid;
  place-items: center;
}

.upload-zone__copy strong {
  display: block;
  font-size: 14px;
  font-weight: 600;
  color: var(--text-primary);
  margin-bottom: 4px;
}

.upload-zone__copy p {
  margin: 0;
  font-size: 12px;
  line-height: 1.6;
  color: var(--text-muted);
}

.file-btn {
  position: relative;
  overflow: hidden;
  cursor: pointer;
}

.file-btn input {
  position: absolute;
  inset: 0;
  opacity: 0;
  cursor: pointer;
}

.upload-zone__msg {
  margin: 0;
  font-size: 12px;
  line-height: 1.5;
  color: var(--color-accent);
}

.notes-zone {
  display: flex;
  flex-direction: column;
}

.notes-textarea {
  flex: 1;
  min-height: 140px;
}

/* ==========================================================================
   Focused Submit CTA
   ========================================================================== */
.submit-area {
  text-align: center;
  padding: 16px 0 8px;
  display: flex;
  flex-direction: column;
  align-items: center;
}

.submit-btn {
  width: 100%;
  max-width: 360px;
}

.submit-caption {
  margin: 12px 0 0;
  font-size: 12px;
  color: var(--text-muted);
}

/* ==========================================================================
   3-Column Editorial Capability Strip (Fig 1 Rhythm)
   ========================================================================== */
.pillars-section {
  margin-top: 64px;
  padding-top: 48px;
  border-top: 1px solid var(--border-subtle);
}

.pillars-head {
  text-align: center;
  margin-bottom: 36px;
}

.pillars-head h2 {
  margin: 8px 0 0;
  font-family: var(--font-display);
  font-size: var(--text-h1);
  font-weight: var(--display-weight);
  letter-spacing: var(--display-tracking);
  line-height: 1.2;
  color: var(--text-primary);
}

.pillars-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 28px;
}

.pillar-item {
  padding: 24px;
  border-radius: var(--radius-card);
  background: var(--bg-subtle);
  border: 1px solid var(--border-subtle);
}

.pillar-num {
  display: inline-block;
  font-family: var(--font-mono);
  font-size: 11px;
  font-weight: 600;
  color: var(--color-accent);
  margin-bottom: 12px;
}

.pillar-item h3 {
  margin: 0 0 8px;
  font-size: 15px;
  font-weight: 600;
  color: var(--text-primary);
}

.pillar-item p {
  margin: 0;
  font-size: 13px;
  line-height: 1.7;
  color: var(--text-secondary);
}

/* ==========================================================================
   Loading & Stream Modal
   ========================================================================== */
.loading-mask {
  position: fixed;
  inset: 0;
  z-index: 200;
  background: var(--bg-overlay);
  backdrop-filter: blur(6px);
  display: grid;
  place-items: center;
  padding: 20px;
}

.stream-modal {
  width: 100%;
  max-width: 580px;
  box-shadow: var(--shadow-elevated);
  border-radius: var(--radius-card);
}

.loading-card {
  background: var(--bg-surface);
  border: 1px solid var(--border-default);
  border-radius: var(--radius-card);
  padding: 32px 36px;
  box-shadow: var(--shadow-elevated);
  text-align: center;
  display: grid;
  justify-items: center;
  gap: 12px;
  max-width: 360px;
}

.loading-title {
  font-size: 16px;
  font-weight: 600;
  color: var(--text-primary);
}

.loading-spinner {
  width: 28px;
  height: 28px;
  border: 2.5px solid var(--border-default);
  border-top-color: var(--color-accent);
  border-radius: 50%;
  animation: spin 0.8s linear infinite;
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}

@media (max-width: 900px) {
  .form-grid--4 {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .pillars-grid {
    grid-template-columns: 1fr;
    gap: 16px;
  }
}

@media (max-width: 768px) {
  .hero {
    padding: 24px 4px 32px;
  }

  .form-grid--3,
  .form-grid--4,
  .assist-grid {
    grid-template-columns: 1fr;
  }

  .pillars-section {
    margin-top: 44px;
    padding-top: 32px;
  }
}
</style>

<template>
  <section v-if="loading" class="result-page">
    <div class="ios-card skeleton" style="height: 120px; margin-bottom: 24px"></div>
    <div class="result-shell">
      <div class="side-placeholder skeleton"></div>
      <div class="result-grid">
        <div class="ios-card skeleton" style="grid-column: span 7; height: 240px"></div>
        <div class="ios-card skeleton" style="grid-column: span 5; height: 240px"></div>
        <div class="ios-card skeleton" style="grid-column: span 7; height: 320px"></div>
        <div class="ios-card skeleton" style="grid-column: span 5; height: 320px"></div>
        <div class="ios-card skeleton" style="grid-column: 1 / -1; height: 260px"></div>
      </div>
    </div>
  </section>

  <section v-else-if="error" class="ios-card error-card">
    <span class="eyebrow">Error</span>
    <h2>无法加载该行程</h2>
    <p class="error-text">{{ error }}</p>
    <RouterLink class="ios-btn ios-btn--primary" to="/">返回规划页</RouterLink>
  </section>

  <section v-else-if="trip" class="result-page">
    <!-- Editorial Report Header -->
    <header class="report-hero">
      <div class="report-hero__left">
        <div class="report-hero__kicker">
          <span class="eyebrow">Itinerary Report</span>
          <span :class="['status-pill', statusClass]">{{ statusLabel }}</span>
        </div>
        <h1 class="report-hero__title">{{ trip.request.city }} · {{ trip.request.days }} 日行程</h1>
        <p class="report-hero__sub">{{ dateRange }} · {{ trip.request.hotel_level || '舒适型' }} · 同行 {{ trip.request.travelers || 1 }} 人</p>
      </div>

      <div class="report-kpis">
        <div class="kpi-item">
          <span>景点点位</span>
          <strong class="tabular-nums">{{ totalSpots }}</strong>
        </div>
        <div class="kpi-item">
          <span>美食推荐</span>
          <strong class="tabular-nums">{{ foodCount }}</strong>
        </div>
        <div class="kpi-item">
          <span>预估总费用</span>
          <strong class="tabular-nums">¥{{ totalCost }}</strong>
        </div>
      </div>
    </header>

    <div class="result-shell">
      <SideNav
        :trip-id="trip.id"
        :saved-message="savedMessage"
        @save="saveTrip"
        @pdf="printPdf"
      />

      <div class="result-main">
        <div class="result-grid">
          <!-- 行程概览 -->
          <section id="overview" class="ios-card plan-card">
            <div class="ios-card__header">
              <div class="card-head__left">
                <span class="card-head__eyebrow">Overview</span>
                <h2 class="card-head__title">行程概览</h2>
              </div>
              <span :class="['status-pill', statusClass]">{{ statusLabel }}</span>
            </div>
            <div class="plan-meta">
              <div class="meta-item"><span>目的地</span><strong>{{ trip.request.city }}</strong></div>
              <div class="meta-item"><span>出行日期</span><strong class="tabular-nums">{{ dateRange }}</strong></div>
              <div class="meta-item"><span>同行人数</span><strong class="tabular-nums">{{ trip.request.travelers || 1 }} 人</strong></div>
            </div>
            <p class="plan-summary">{{ summary }}</p>
            <div class="tips-box">
              <h4>旅行提示</h4>
              <ul>
                <li v-for="(tip, index) in tips" :key="index">{{ tip }}</li>
              </ul>
            </div>
            <ViolationBanner :violations="trip.violations" />
          </section>

          <!-- 预算明细 -->
          <section id="budget" class="ios-card budget-card">
            <div class="ios-card__header">
              <div class="card-head__left">
                <span class="card-head__eyebrow">Budget Breakdown</span>
                <h2 class="card-head__title">预算明细</h2>
              </div>
              <span class="ios-muted">{{ trip.request.hotel_level || '舒适型' }}</span>
            </div>
            <CostPanel :itinerary="trip.itinerary" :request="trip.request" />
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
            <div class="ios-card__header">
              <div class="card-head__left">
                <span class="card-head__eyebrow">Spatial Route</span>
                <h2 class="card-head__title">景点地图</h2>
              </div>
              <span class="ios-muted tabular-nums">{{ mapPoints.length }} 个点位</span>
            </div>
            <AmapTripMap :points="mapPoints" />
          </section>

          <!-- 天气 -->
          <section id="weather" class="ios-card weather-card">
            <div class="ios-card__header">
              <div class="card-head__left">
                <span class="card-head__eyebrow">Forecast</span>
                <h2 class="card-head__title">天气信息</h2>
              </div>
              <span class="ios-muted">未来 5 天</span>
            </div>
            <WeatherPanel :city="trip.request.city" />
          </section>

          <!-- 攻略参考 -->
          <section class="ios-card full">
            <div class="ios-card__header">
              <div class="card-head__left">
                <span class="card-head__eyebrow">Travel Guides</span>
                <h2 class="card-head__title">攻略参考</h2>
              </div>
            </div>
            <GuideEvidence :hits="guides" />
          </section>

          <!-- 智能调整 -->
          <section id="adjust" class="ios-card full">
            <div class="ios-card__header">
              <div class="card-head__left">
                <span class="card-head__eyebrow">Adjust Itinerary</span>
                <h2 class="card-head__title">智能调整行程</h2>
              </div>
              <span class="ios-muted">按天或整体微调</span>
            </div>
            <div class="adjust-grid">
              <div>
                <label class="ios-label">调整范围</label>
                <select v-model="adjustScope" class="ios-select">
                  <option>全部行程</option>
                  <option v-for="day in trip.itinerary.days" :key="day.day">第{{ day.day }}天</option>
                </select>
              </div>
              <button type="button" class="ios-btn ios-btn--primary adjust-btn" :disabled="revising" @click="revise">
                {{ revising ? '调整中…' : '应用调整' }}
              </button>
            </div>
            <label class="ios-label" style="margin-top: 16px">调整说明</label>
            <textarea
              v-model="adjustNote"
              class="ios-textarea"
              rows="3"
              placeholder="例如：第 1 天别太早起，把博物馆换成户外景点"
            />
            <div v-if="revising" style="margin-top: 16px">
              <AgentStreamPanel
                title="正在为你调整行程…"
                :steps="reviseSteps"
                cancelable
                @cancel="cancelRevise"
              />
            </div>
            <p v-if="adjustError" class="error-text">{{ adjustError }}</p>
          </section>

          <!-- 每天花费 -->
          <section id="cost" class="ios-card full">
            <div class="ios-card__header">
              <div class="card-head__left">
                <span class="card-head__eyebrow">Daily Expenses</span>
                <h2 class="card-head__title">每天花费</h2>
              </div>
            </div>
            <div class="table-wrap">
              <table class="cost-table tabular-nums">
                <thead>
                  <tr>
                    <th>项目</th>
                    <th v-for="item in dailyCosts" :key="item.day">第 {{ item.day }} 天</th>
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
            <p class="table-note">费用仅供参考，实际以预订信息为准。</p>
          </section>

          <!-- 重点景点明细 -->
          <section id="highlights" class="ios-card full">
            <div class="ios-card__header">
              <div class="card-head__left">
                <span class="card-head__eyebrow">Daily Highlights</span>
                <h2 class="card-head__title">重点景点</h2>
              </div>
              <span class="ios-muted tabular-nums">精选 {{ highlights.length }} 处代表点位</span>
            </div>
            <div class="highlight-grid">
              <article v-for="item in highlights" :key="item.day" class="highlight-card">
                <div class="highlight-photo" :style="{ background: item.gradient }">
                  <img v-if="item.photo" :src="item.photo" :alt="item.name" class="highlight-img" @error="hideImage" />
                  <span v-else class="photo-emoji">{{ item.emoji }}</span>
                  <span class="photo-day tabular-nums">Day {{ item.day }}</span>
                </div>
                <div class="highlight-body">
                  <h4>{{ item.name }}</h4>
                  <div class="highlight-meta tabular-nums">
                    <span>{{ item.categoryLabel }}</span>
                    <span v-if="item.rating">★ {{ item.rating }}</span>
                    <span>{{ item.ticket > 0 ? `¥${item.ticket}` : '免费' }}</span>
                  </div>
                  <p class="highlight-address">{{ item.address }}</p>
                  <p class="highlight-desc">{{ item.description }}</p>
                </div>
              </article>
            </div>
          </section>

          <!-- 每日行程 -->
          <section id="days" class="ios-card full">
            <div class="ios-card__header">
              <div class="card-head__left">
                <span class="card-head__eyebrow">Day-by-Day Schedule</span>
                <h2 class="card-head__title">每日行程</h2>
              </div>
              <span class="ios-muted tabular-nums">{{ trip.itinerary.days.length }} 天安排</span>
            </div>
            <DayPlanCard
              v-for="day in trip.itinerary.days"
              :key="day.day"
              :day="day"
              :hotel-name="hotelName"
              :hotel-level="hotelLevel"
              :local-transport-per-day="localTransportPerDay"
              :total-days="trip.itinerary.days.length"
              :transit-legs="transitLegsForDay(day.day)"
            />
          </section>
        </div>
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
import CostPanel from '../components/CostPanel.vue'
import DayPlanCard from '../components/DayPlanCard.vue'
import GuideEvidence from '../components/GuideEvidence.vue'
import RevisionDiffCard from '../components/RevisionDiffCard.vue'
import SideNav from '../components/SideNav.vue'
import ViolationBanner from '../components/ViolationBanner.vue'
import WeatherPanel from '../components/WeatherPanel.vue'
import type { AgentTraceStep, DayPlan, GuideHit, LocalTransitLeg, Spot, TripDetail } from '../types'

const props = defineProps<{ id: string }>()
const router = useRouter()
const trip = ref<TripDetail | null>(null)
const guides = ref<GuideHit[]>([])
const loading = ref(true)
const error = ref('')
const revising = ref(false)
const reviseSteps = ref<AgentTraceStep[]>([])
let reviseController: AbortController | null = null
const savedMessage = ref('')
const adjustScope = ref('全部行程')
const adjustNote = ref('')
const adjustError = ref('')

const breakdown = computed(() => trip.value?.itinerary.budget_breakdown)
const hotelName = computed(() => breakdown.value?.hotel_name || undefined)
const hotelLevel = computed(() => breakdown.value?.hotel_level || trip.value?.request.hotel_level || '舒适型')
const totalSpots = computed(() => trip.value?.itinerary.days.reduce((sum, day) => sum + day.spots.filter((spot) => spot.category !== 'food').length, 0) ?? 0)
const foodCount = computed(() => trip.value?.itinerary.days.reduce((sum, day) => sum + day.spots.filter((spot) => spot.category === 'food').length, 0) ?? 0)
const ticketTotal = computed(() => {
  const perPerson =
    trip.value?.itinerary.days.reduce(
      (sum, day) => sum + day.spots.filter((spot) => spot.category !== 'food').reduce((s, spot) => s + (spot.ticket_cny || 0), 0),
      0,
    ) ?? 0
  return Math.round(perPerson * Math.max(1, trip.value?.request.travelers || 1))
})
const totalCost = computed(() => breakdown.value?.total ?? ticketTotal.value)
const statusClass = computed(() => {
  const status = trip.value?.status ?? ''
  if (status === 'success') return 'status-pill--success'
  if (status === 'partial') return 'status-pill--partial'
  return 'status-pill--error'
})
const statusLabel = computed(() => {
  const map: Record<string, string> = { success: '已就绪', partial: '待完善', error: '失败', honest_fail: '无法满足' }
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
  if (hotelName.value) result.push(`住宿：${hotelName.value}（${hotelLevel.value}${breakdown.value?.hotel_rating ? `，★${breakdown.value.hotel_rating}` : ''}）`)
  const train = breakdown.value?.intercity_recommended_train
  if (train?.trip) {
    result.push(`城际交通参考：${train.trip}（${train.departure_station || ''}${train.departure_time ? ` ${train.departure_time}` : ''} → ${train.arrival_station || ''}${train.arrival_time ? ` ${train.arrival_time}` : ''}，单程约 ¥${train.one_way_cny ?? '--'}）`)
  }
  if (foodCount.value) result.push(`美食推荐 ${foodCount.value} 个，见「餐饮建议」。`)
  result.push('出发前查看天气，热门展馆建议提前预约。')
  return result
})
function transitLegsForDay(dayNum: number): LocalTransitLeg[] {
  return (breakdown.value?.local_transit_legs ?? []).filter((leg) => leg.day === dayNum)
}

function dayThemeLabel(day: DayPlan): string {
  const categories = day.spots.filter((spot) => spot.category !== 'food').map((spot) => spot.category)
  if (categories.includes('museum') || categories.includes('attraction')) return '历史人文'
  if (categories.includes('park') || categories.includes('nature')) return '自然休闲'
  if (categories.includes('art')) return '艺术展览'
  if (categories.includes('night')) return '夜景漫步'
  return '城市漫游'
}

/** 提取行程中所有非美食景点并附上日期与当日主题，组装供地图组件渲染的点位数组。 */
const mapPoints = computed<MapPoint[]>(() => {
  const points: MapPoint[] = []
  const startRaw = trip.value?.request.dates
  const startBase = startRaw ? new Date(startRaw) : null
  const validStart = startBase && !Number.isNaN(startBase.getTime()) ? startBase : null
  for (const day of trip.value?.itinerary.days ?? []) {
    const theme = dayThemeLabel(day)
    let dateLabel = ''
    if (validStart) {
      const d = new Date(validStart.getTime() + (day.day - 1) * 86400000)
      dateLabel = `${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
    }
    for (const spot of day.spots) {
      if (spot.category === 'food') continue
      points.push({
        key: `${day.day}-${spot.poi_id}`,
        day: day.day,
        date: dateLabel,
        theme,
        name: spot.name,
        address: spot.address || '地址待补充',
        lat: spot.lat,
        lon: spot.lon,
        start: spot.start,
        end: spot.end,
        rating: spot.rating,
        ticket: spot.ticket_cny,
        photo: spot.photo || spot.photos?.[0] || '',
        description: spot.tags?.length ? spot.tags.slice(0, 3).join(' · ') : '',
      })
    }
  }
  return points
})
const localTransportPerDay = computed(() => {
  const days = trip.value?.request.days || 1
  return Math.round((breakdown.value?.local_transport ?? 0) / Math.max(days, 1))
})
/** 按天分摊费用账单：门票按非美食点位乘以同行人数计，餐饮与市内交通按天均摊，城际往返路费计入第 1 天，住宿仅计入过夜天。 */
const dailyCosts = computed(() => {
  const days = trip.value?.itinerary.days ?? []
  const b = breakdown.value
  if (!b || days.length === 0) return []
  const travelers = Math.max(1, b.travelers || trip.value?.request.travelers || 1)
  const mealPerDay = Math.round(b.meals / days.length)
  const transportPerDay = Math.round(b.local_transport / days.length)
  const hotelPerNight = b.hotel_nights > 0 ? Math.round(b.hotel / b.hotel_nights) : 0
  return days.map((day: DayPlan, index: number) => {
    const perPersonTicket = day.spots
      .filter((spot) => spot.category !== 'food')
      .reduce((sum, spot) => sum + (spot.ticket_cny || 0), 0)
    const ticket = Math.round(perPersonTicket * travelers)
    const hotel = index < b.hotel_nights ? hotelPerNight : 0
    const transport = transportPerDay + (index === 0 ? b.intercity_transport : 0)
    return { day: day.day, ticket, meals: mealPerDay, transport, hotel, total: ticket + mealPerDay + transport + hotel }
  })
})
const CATEGORY_INFO: Record<string, { label: string; emoji: string; gradient: string }> = {
  attraction: { label: '景点', emoji: '🏛️', gradient: 'linear-gradient(155deg,#1d2b53,#4e6694)' },
  museum: { label: '博物馆', emoji: '🏺', gradient: 'linear-gradient(155deg,#2a264a,#675e96)' },
  park: { label: '公园', emoji: '🌳', gradient: 'linear-gradient(155deg,#1f4542,#558b7e)' },
  food: { label: '美食', emoji: '🍜', gradient: 'linear-gradient(155deg,#5a3736,#c98d68)' },
  art: { label: '艺术', emoji: '🎨', gradient: 'linear-gradient(155deg,#482d52,#9b6a8e)' },
  night: { label: '夜景', emoji: '🌃', gradient: 'linear-gradient(155deg,#121933,#33477a)' },
}
function categoryInfo(category?: string) {
  return CATEGORY_INFO[category ?? ''] ?? CATEGORY_INFO.attraction
}
/** 为单日行程挑选 1 处最具代表性的重点景点（优先有实景图且评分最高者）用于画廊展示。 */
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

function saveTrip() {
  if (!trip.value) return
  localStorage.setItem('last_trip_id', String(trip.value.id))
  savedMessage.value = '已保存到历史行程'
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

function cancelRevise() {
  reviseController?.abort()
}

/** 发起流式局部行程修订：支持按范围锁定其余天数、实时更新等待进度，成功后跳转到新版本结果页。 */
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
    const response = await reviseTripStream(trip.value.id, instruction, adjustScope.value, 'hybrid', {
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
      adjustError.value = '未能生成调整后的行程，请换种说法再试'
    }
  } catch (err) {
    if ((err as { name?: string })?.name === 'AbortError') {
      adjustError.value = '已取消本次调整'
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
.result-page {
  display: flex;
  flex-direction: column;
  gap: 28px;
}

/* ==========================================================================
   Editorial Report Hero
   ========================================================================== */
.report-hero {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 24px;
  padding: 12px 0 28px;
  border-bottom: 1px solid var(--border-subtle);
  flex-wrap: wrap;
}

.report-hero__kicker {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 10px;
}

.report-hero__title {
  margin: 0 0 8px;
  font-family: var(--font-display);
  font-size: var(--text-display);
  font-weight: var(--display-weight);
  line-height: 1.12;
  letter-spacing: var(--display-tracking);
  color: var(--text-primary);
}

.report-hero__sub {
  margin: 0;
  font-size: 14px;
  color: var(--text-secondary);
}

.report-kpis {
  display: grid;
  grid-template-columns: repeat(3, minmax(108px, auto));
  gap: 12px;
}

.kpi-item {
  padding: 14px 18px;
  border-radius: 14px;
  background: var(--bg-subtle);
  border: 1px solid var(--border-subtle);
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.kpi-item span {
  font-size: 11px;
  font-weight: 500;
  color: var(--text-muted);
}

.kpi-item strong {
  font-size: 22px;
  font-weight: 700;
  color: var(--text-primary);
  line-height: 1.2;
}

/* ==========================================================================
   Main Layout Grid
   ========================================================================== */
.result-shell {
  display: grid;
  grid-template-columns: 224px minmax(0, 1fr);
  gap: 24px;
  align-items: start;
}

.result-main {
  min-width: 0;
}

.result-grid {
  display: grid;
  grid-template-columns: repeat(12, minmax(0, 1fr));
  gap: 20px;
}

.plan-card { grid-column: span 7; }
.budget-card { grid-column: span 5; }
.map-card { grid-column: span 7; display: flex; flex-direction: column; }
.weather-card { grid-column: span 5; }
.full { grid-column: 1 / -1; }

.side-placeholder {
  height: 360px;
  border-radius: var(--radius-card);
  border: 1px solid var(--border-subtle);
}

.skeleton {
  background: linear-gradient(100deg, var(--skeleton-a) 25%, var(--skeleton-b) 50%, var(--skeleton-a) 75%);
  background-size: 300% 100%;
  animation: shimmer 1.4s ease infinite;
}

@keyframes shimmer {
  0% { background-position: 100% 0; }
  100% { background-position: 0 0; }
}

.error-card {
  max-width: 480px;
  margin: 48px auto;
  text-align: center;
  display: grid;
  justify-items: center;
  gap: 12px;
  padding: 36px;
}

.error-card h2 {
  margin: 0;
  font-size: 20px;
  color: var(--text-primary);
}

/* ==========================================================================
   Overview Details
   ========================================================================== */
.plan-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 12px 28px;
  padding-bottom: 16px;
  margin-bottom: 14px;
  border-bottom: 1px solid var(--border-subtle);
}

.meta-item {
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.meta-item span {
  font-size: 11px;
  color: var(--text-muted);
}

.meta-item strong {
  font-size: 14px;
  color: var(--text-primary);
  font-weight: 600;
}

.plan-summary {
  margin: 0 0 16px;
  font-size: 14px;
  line-height: 1.75;
  color: var(--text-secondary);
}

.tips-box {
  background: var(--bg-subtle);
  border: 1px solid var(--border-subtle);
  border-radius: 12px;
  padding: 14px 16px;
}

.tips-box h4 {
  margin: 0 0 8px;
  font-size: 12px;
  font-weight: 600;
  letter-spacing: 0.04em;
  text-transform: uppercase;
  color: var(--text-muted);
}

.tips-box ul {
  margin: 0;
  padding-left: 18px;
}

.tips-box li {
  font-size: 13px;
  line-height: 1.7;
  color: var(--text-secondary);
}

/* ==========================================================================
   Adjust Panel
   ========================================================================== */
.adjust-grid {
  display: flex;
  align-items: flex-end;
  gap: 14px;
}

.adjust-grid > div {
  flex: 1;
  max-width: 280px;
}

.adjust-btn {
  height: 42px;
}

/* ==========================================================================
   Daily Cost Table
   ========================================================================== */
.table-wrap {
  overflow-x: auto;
}

.cost-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
}

.cost-table th,
.cost-table td {
  padding: 12px 14px;
  text-align: left;
  border-bottom: 1px solid var(--border-subtle);
  white-space: nowrap;
}

.cost-table thead th {
  background: var(--bg-subtle);
  color: var(--text-muted);
  font-size: 12px;
  font-weight: 600;
}

.cost-table tbody td {
  color: var(--text-primary);
}

.cost-table tbody td:first-child {
  color: var(--text-secondary);
  font-weight: 500;
}

.cost-table .row-total td {
  font-weight: 700;
  color: var(--text-primary);
  background: var(--bg-subtle);
  border-bottom: none;
}

.table-note {
  margin: 10px 0 0;
  font-size: 12px;
  color: var(--text-muted);
}

/* ==========================================================================
   Highlight Spots Gallery
   ========================================================================== */
.highlight-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
  gap: 16px;
}

.highlight-card {
  border: 1px solid var(--border-default);
  border-radius: 14px;
  overflow: hidden;
  background: var(--bg-surface);
  transition: border-color 0.18s ease, transform 0.18s ease, box-shadow 0.18s ease;
}

.highlight-card:hover {
  border-color: var(--border-strong);
  transform: translateY(-2px);
  box-shadow: var(--shadow-card-hover);
}

.highlight-photo {
  height: 164px;
  position: relative;
  overflow: hidden;
  display: grid;
  place-items: center;
}

.highlight-img {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.photo-emoji {
  font-size: 36px;
  filter: drop-shadow(0 6px 14px rgba(0, 0, 0, 0.25));
}

.photo-day {
  position: absolute;
  top: 10px;
  left: 10px;
  font-size: 11px;
  font-weight: 600;
  color: #ffffff;
  background: rgba(18, 18, 24, 0.56);
  backdrop-filter: blur(8px);
  border: 1px solid rgba(255, 255, 255, 0.2);
  border-radius: 999px;
  padding: 3px 10px;
}

.highlight-body {
  padding: 14px 16px 16px;
}

.highlight-body h4 {
  margin: 0 0 6px;
  font-size: 15px;
  font-weight: 600;
  color: var(--text-primary);
}

.highlight-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  font-size: 12px;
  color: var(--text-muted);
}

.highlight-address {
  margin: 8px 0 0;
  font-size: 12px;
  color: var(--text-secondary);
}

.highlight-desc {
  margin: 6px 0 0;
  font-size: 12px;
  line-height: 1.6;
  color: var(--text-muted);
}

@media (max-width: 1080px) {
  .result-shell {
    grid-template-columns: 1fr;
  }

  .result-grid {
    grid-template-columns: 1fr;
  }

  .plan-card,
  .budget-card,
  .map-card,
  .weather-card,
  .full {
    grid-column: auto;
  }
}

@media (max-width: 768px) {
  .report-kpis {
    width: 100%;
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }

  .kpi-item {
    padding: 12px;
  }

  .kpi-item strong {
    font-size: 18px;
  }
}

@media (max-width: 640px) {
  .adjust-grid {
    flex-direction: column;
    align-items: stretch;
  }

  .adjust-grid > div {
    max-width: none;
  }
}
</style>

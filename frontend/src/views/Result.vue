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
    <SideNav :trip-id="trip.id" :saved-message="savedMessage" @save="saveTrip" @pdf="printPdf" />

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
            <summary>8 类硬断言校验 · 通过 {{ passedChecks }}/{{ trip.checks.length }}</summary>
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
          <div class="ios-card__header"><span>📚 攻略引用</span><span class="ios-muted">本地攻略 / 小红书 / 通用</span></div>
          <GuideEvidence :hits="guides" />
        </section>

        <!-- 智能调整 -->
        <section id="adjust" class="ios-card full">
          <div class="ios-card__header"><span>🧩 智能调整行程</span><span class="ios-muted">G3 确定性规划</span></div>
          <div class="adjust-grid">
            <div>
              <label class="ios-label">调整范围</label>
              <select v-model="adjustScope" class="ios-select">
                <option>全部行程</option>
                <option v-for="day in trip.itinerary.days" :key="day.day">第{{ day.day }}天</option>
              </select>
            </div>
            <button class="ios-btn ios-btn--primary adjust-btn" :disabled="regenerating" @click="regenerate">
              {{ regenerating ? '重新生成中…' : '再规划一版' }}
            </button>
          </div>
          <label class="ios-label" style="margin-top: 12px">调整说明</label>
          <textarea v-model="adjustNote" class="ios-textarea" rows="3" placeholder="例如：节奏更轻松一点，减少固定安排" />
          <p class="adjust-hint">
            当前引擎为 G3 确定性规划：按钮会按相同偏好重新生成一版；若想改预算/酒店/兴趣，请回规划页调整后重新生成。
          </p>
        </section>

        <!-- 每天花费 -->
        <section id="cost" class="ios-card full">
          <div class="ios-card__header"><span>📊 每天花费</span><span class="ios-muted">估算，非实时报价</span></div>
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
          <p class="table-note">餐饮/市内交通/住宿为按天均摊估算；城际路费 ¥{{ intercityCost }} 计入第 1 天交通，总额与预算明细一致（四舍五入可能有 ±几元误差）。</p>
        </section>

        <!-- 重点景点明细 -->
        <section id="highlights" class="ios-card full">
          <div class="ios-card__header"><span>🏞️ 重点景点明细</span><span class="ios-muted">每天精选 1 个</span></div>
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
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { searchGuides } from '../api/guides'
import { toApiError } from '../api/client'
import { generateTrip, getTrip } from '../api/trip'
import AmapTripMap, { type MapPoint } from '../components/AmapTripMap.vue'
import CheckList from '../components/CheckList.vue'
import CostPanel from '../components/CostPanel.vue'
import DayPlanCard from '../components/DayPlanCard.vue'
import GuideEvidence from '../components/GuideEvidence.vue'
import SideNav from '../components/SideNav.vue'
import ViolationBanner from '../components/ViolationBanner.vue'
import WeatherPanel from '../components/WeatherPanel.vue'
import type { DayPlan, GuideHit, Spot, TripDetail } from '../types'

const props = defineProps<{ id: string }>()
const router = useRouter()
const trip = ref<TripDetail | null>(null)
const guides = ref<GuideHit[]>([])
const loading = ref(true)
const error = ref('')
const regenerating = ref(false)
const savedMessage = ref('')
const adjustScope = ref('全部行程')
const adjustNote = ref('')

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
    `估算总费用 ¥${totalCost.value}（含酒店/餐饮/交通/门票），${trip.value.checks.length ? `${passedChecks.value}/${trip.value.checks.length} 类硬断言通过` : '待校验'}。` +
    (foodCount.value ? `含 ${foodCount.value} 个美食推荐，见每日行程「餐饮建议」。` : '')
})
const tips = computed(() => {
  if (!trip.value) return []
  const result: string[] = []
  const constraints = trip.value.request.constraints.map((item) => item.text).filter(Boolean)
  if (constraints.length) result.push(`已记录偏好：${constraints.slice(0, 3).join('、')}`)
  result.push(`预算 ¥${trip.value.request.budget_cny ?? '未设置'}，当前估算总费用 ¥${totalCost.value}。`)
  if (hotelName.value) result.push(`住宿：${hotelName.value}（${hotelLevel.value}${breakdown.value?.hotel_rating ? `，⭐${breakdown.value.hotel_rating}` : ''}）`)
  if (foodCount.value) result.push(`美食推荐 ${foodCount.value} 个，已放入每日行程的「餐饮建议」，不占用景点名额。`)
  result.push('出发前查看天气，雨天建议准备室内备选；热门展馆请提前 1–3 天预约。')
  result.push(`${trip.value.request.origin_city ? `城际路费按 ${trip.value.request.origin_city} 出发估算；` : ''}市内交通按天估算，早晚高峰预留时间。`)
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
  const spot: Spot | undefined = [...candidates].sort((a, b) => (b.rating || 0) - (a.rating || 0))[0]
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

async function regenerate() {
  if (!trip.value) return
  regenerating.value = true
  try {
    const request = { ...trip.value.request }
    const response = await generateTrip(request, 'g3')
    if (response.trip_id) {
      localStorage.setItem('last_trip_id', String(response.trip_id))
      router.push(`/result/${response.trip_id}`)
      window.scrollTo({ top: 0, behavior: 'smooth' })
    }
  } catch (err) {
    error.value = toApiError(err).message
  } finally {
    regenerating.value = false
  }
}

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

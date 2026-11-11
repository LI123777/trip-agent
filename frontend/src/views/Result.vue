<template>
  <section v-if="loading" class="result-page">
    <div class="ios-card skeleton-card sidebar-skeleton"></div>
    <div class="result-content">
      <div class="ios-card span-2 skeleton-card" style="height: 130px"></div>
      <div class="ios-card skeleton-card" style="height: 180px"></div>
      <div class="ios-card skeleton-card" style="height: 180px"></div>
      <div class="ios-card span-2 skeleton-card" style="height: 240px"></div>
    </div>
  </section>
  <section v-else-if="error" class="ios-card ios-empty">
    <p class="error-text">{{ error }}</p>
    <RouterLink class="ios-btn ios-btn--primary" to="/">返回规划页</RouterLink>
  </section>
  <section v-else-if="trip" class="result-page">
    <aside class="sidebar">
      <div class="sidebar__section">
        <div class="sidebar__label">操作</div>
        <RouterLink class="ios-btn ios-btn--ghost sidebar__btn" to="/">← 返回规划</RouterLink>
        <RouterLink class="ios-btn ios-btn--ghost sidebar__btn" to="/history">历史列表</RouterLink>
        <button class="ios-btn ios-btn--ghost sidebar__btn" :disabled="regenerating" @click="regenerate">
          {{ regenerating ? '生成中...' : '再规划一版' }}
        </button>
      </div>
      <div class="sidebar__divider"></div>
      <div class="sidebar__section">
        <div class="sidebar__label">导出</div>
        <a class="ios-btn ios-btn--ghost sidebar__btn" :href="`/api/trip/${trip.id}/export.md`" target="_blank">导出 Markdown</a>
      </div>
    </aside>

    <div class="result-content">
      <!-- 概览 -->
      <div class="ios-card span-2">
        <div class="overview-head">
          <h2 class="overview-title">{{ trip.request.city }} · {{ trip.request.days }} 天行程</h2>
          <span :class="['status-pill', statusClass]">{{ statusLabel }}</span>
        </div>
        <div class="overview-meta">
          <span>兴趣：{{ trip.request.interests.join('、') || '无' }}</span>
          <span>预算：{{ trip.request.budget_cny ? `¥${trip.request.budget_cny}` : '未设置' }}</span>
          <span>酒店：{{ trip.itinerary.budget_breakdown?.hotel_name || trip.request.hotel_level || '舒适型' }}</span>
          <span>同行：{{ trip.request.travelers || 1 }} 人（{{ trip.request.group || '无特殊' }}）</span>
          <span>出发地：{{ trip.request.origin_city || '未填' }}</span>
          <span>生成时间：{{ formatTime(trip.created_at) }}</span>
        </div>
        <p class="overview-summary">
          共 {{ totalSpots }} 个景点 · 门票 ¥{{ ticketTotal }} · 估算总费用 ¥{{ totalCost }} · 耗时 {{ trip.duration_ms }}ms
          <template v-if="trip.request.constraints.length">· 约束：{{ trip.request.constraints.map((item) => item.text).join('、') }}</template>
        </p>
        <ViolationBanner :violations="trip.violations" />
      </div>

      <!-- 校验 -->
      <div class="ios-card">
        <div class="ios-card__header"><span>✅ 硬断言校验</span><span class="ios-muted">{{ passedChecks }}/{{ trip.checks.length }}</span></div>
        <CheckList :checks="trip.checks" />
      </div>

      <!-- 预算与耗时 -->
      <div class="ios-card">
        <div class="ios-card__header"><span>💰 预算与成本</span></div>
        <CostPanel
          :itinerary="trip.itinerary"
          :request="trip.request"
          :duration-ms="trip.duration_ms"
          :cost-cny="trip.cost_cny"
          :token-usage="trip.token_usage"
        />
      </div>

      <!-- 酒店 -->
      <div class="ios-card">
        <div class="ios-card__header"><span>🏨 酒店</span><span class="ios-muted">{{ trip.request.hotel_level || '舒适型' }}</span></div>
        <HotelCard :breakdown="trip.itinerary.budget_breakdown" />
      </div>

      <!-- 天气 -->
      <div class="ios-card">
        <div class="ios-card__header"><span>🌤 天气（未来 5 天）</span></div>
        <WeatherPanel :city="trip.request.city" />
      </div>

      <!-- 攻略引用 -->
      <div class="ios-card">
        <div class="ios-card__header"><span>📚 攻略引用（RAG）</span></div>
        <GuideEvidence :hits="guides" />
      </div>

      <!-- 地图 -->
      <div class="ios-card span-2">
        <div class="ios-card__header"><span>🗺 景点地图</span><span class="ios-muted">{{ mapPoints.length }} 个点位</span></div>
        <AmapTripMap :points="mapPoints" />
      </div>

      <!-- 每日行程 -->
      <div class="ios-card span-2">
        <div class="ios-card__header"><span>📅 每日行程</span></div>
        <div class="day-list">
          <DayPlanCard v-for="day in trip.itinerary.days" :key="day.day" :day="day" />
        </div>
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
import HotelCard from '../components/HotelCard.vue'
import ViolationBanner from '../components/ViolationBanner.vue'
import WeatherPanel from '../components/WeatherPanel.vue'
import type { GuideHit, TripDetail } from '../types'

const props = defineProps<{ id: string }>()
const router = useRouter()
const trip = ref<TripDetail | null>(null)
const guides = ref<GuideHit[]>([])
const loading = ref(true)
const error = ref('')
const regenerating = ref(false)

const totalSpots = computed(() => trip.value?.itinerary.days.reduce((sum, day) => sum + day.spots.length, 0) ?? 0)
const ticketTotal = computed(() =>
  trip.value?.itinerary.days.reduce((sum, day) => sum + day.spots.reduce((s, spot) => s + (spot.ticket_cny || 0), 0), 0) ?? 0,
)
const totalCost = computed(() => trip.value?.itinerary.budget_breakdown?.total ?? ticketTotal.value)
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
const mapPoints = computed<MapPoint[]>(() => {
  const points: MapPoint[] = []
  for (const day of trip.value?.itinerary.days ?? []) {
    for (const spot of day.spots) {
      points.push({ key: `${day.day}-${spot.poi_id}`, day: day.day, name: spot.name, lat: spot.lat, lon: spot.lon, rating: spot.rating })
    }
  }
  return points
})

function formatTime(value?: string): string {
  if (!value) return '未记录'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString()
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    trip.value = await getTrip(props.id)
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
    const response = await generateTrip(trip.value.request, 'g3')
    if (response.trip_id) router.push(`/result/${response.trip_id}`)
  } catch (err) {
    error.value = toApiError(err).message
  } finally {
    regenerating.value = false
  }
}

onMounted(load)
</script>

<style scoped>
.ios-empty { text-align: center; padding: 60px 20px; }
.skeleton-card { position: relative; overflow: hidden; background: #fff; border-radius: 12px; box-shadow: 0 1px 3px rgba(0, 0, 0, 0.06); min-height: 120px; }
.skeleton-card::after {
  content: ""; position: absolute; inset: 0;
  background: linear-gradient(90deg, rgba(238, 242, 255, 0.2) 25%, rgba(226, 232, 240, 0.75) 37%, rgba(238, 242, 255, 0.2) 63%);
  background-size: 400% 100%;
  animation: shimmer 1.4s ease infinite;
}
.sidebar-skeleton { min-height: 260px; }
@keyframes shimmer { 0% { background-position: 100% 50%; } 100% { background-position: 0 50%; } }
.result-page { display: grid; grid-template-columns: 180px 1fr; gap: 16px; align-items: start; }
.sidebar { position: sticky; top: 76px; padding: 14px; border-radius: 12px; background: #fff; box-shadow: 0 1px 3px rgba(0, 0, 0, 0.08); display: grid; gap: 8px; }
.sidebar__section { display: grid; gap: 6px; }
.sidebar__label { font-size: 12px; font-weight: 600; color: var(--ios-subtext); padding: 2px 4px; }
.sidebar__btn { text-align: left; display: block; }
.sidebar__divider { height: 0.5px; background: var(--ios-border); margin: 4px 0; }
.result-content { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
.span-2 { grid-column: 1 / -1; }
.overview-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 8px; }
.overview-title { margin: 0; font-size: 22px; font-weight: 700; }
.overview-meta { display: flex; flex-wrap: wrap; gap: 8px 18px; font-size: 13px; color: var(--ios-subtext); }
.overview-summary { margin: 12px 0 0; font-size: 14px; color: #3c3c43; line-height: 1.7; }
.day-list { display: grid; gap: 10px; }
@media (max-width: 960px) {
  .result-page { grid-template-columns: 1fr; }
  .sidebar { position: static; display: flex; flex-wrap: wrap; gap: 8px; }
  .sidebar__label, .sidebar__divider { display: none; }
  .result-content { grid-template-columns: 1fr; }
}
</style>

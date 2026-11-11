<template>
  <section class="home-page">
    <div class="hero">
      <div class="hero-badges">
        <span class="hero-badge">全国 {{ cityCount }} 城</span>
        <span class="hero-badge">本地数据 {{ localTotal }} 城</span>
        <span class="hero-badge">8 类硬断言</span>
        <span class="hero-badge">小红书攻略</span>
      </div>
      <h1>让 AI 帮你排一段可行的旅程</h1>
      <p>大模型理解偏好与截图，CP-SAT 保证时间/预算/营业时间可行；覆盖 {{ cityCount }} 座城市。</p>
      <div class="popular-cities">
        <span class="ios-muted">热门：</span>
        <button v-for="item in popularCities" :key="item" class="popular-chip" :class="{ 'popular-chip--active': city === item }" @click="selectCity(item)">{{ item }}</button>
      </div>
    </div>

    <!-- 目的地与日期 -->
    <div class="ios-card">
      <div class="ios-card__header"><span>📍 目的地与日期</span><span class="ios-muted">{{ dayCount }} 天</span></div>
      <div class="form-grid form-grid--3">
        <div>
          <label class="ios-label">省份 / 城市（全国）</label>
          <input v-model="citySearch" class="ios-input" placeholder="搜索城市，如 洛阳 / 桂林" />
          <select v-model="city" class="ios-select" style="margin-top: 6px">
            <optgroup v-for="(cities, province) in filteredProvinces" :key="province" :label="province">
              <option v-for="item in cities" :key="item" :value="item">{{ item }}</option>
            </optgroup>
          </select>
          <p v-if="filteredCityCount === 0" class="ios-muted" style="margin: 6px 0 0">没有匹配的城市</p>
          <p v-else-if="!isLocalCity" class="city-hint">该城市暂无本地数据，首次生成会在线拉取 POI/酒店（约 5–15 秒）。</p>
        </div>
        <div>
          <label class="ios-label">开始日期</label>
          <input v-model="startDate" type="date" class="ios-input" />
        </div>
        <div>
          <label class="ios-label">结束日期</label>
          <input v-model="endDate" type="date" class="ios-input" />
        </div>
      </div>
    </div>

    <!-- 偏好设置 -->
    <div class="ios-card">
      <div class="ios-card__header"><span>⚙️ 偏好设置</span></div>
      <div class="form-grid form-grid--3">
        <div>
          <label class="ios-label">预算（元）</label>
          <input v-model.number="budget" type="number" min="0" step="100" class="ios-input" />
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
            <option value="g3">快速（CP-SAT，免费）</option>
            <option value="g2">高质量（LLM Agent，较慢）</option>
          </select>
        </div>
      </div>

      <div class="form-grid form-grid--3" style="margin-top: 12px">
        <div>
          <label class="ios-label">出发城市（用于估算路费）</label>
          <select v-model="originCity" class="ios-select">
            <option value="">不计算路费</option>
            <option v-for="item in allCities" :key="item" :value="item">{{ item }}</option>
          </select>
        </div>
        <div>
          <label class="ios-label">同行人数</label>
          <input v-model.number="travelers" type="number" min="1" max="20" class="ios-input" />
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

      <p class="ios-muted" style="margin-top: 8px">
        酒店优先携程 API / MCP 实时价，路费优先 MCP / 高德实时路径；未配置或查询失败时自动降级为估算。
      </p>

      <div class="chip-block">
        <label class="ios-label">选择酒店（具体到名称，可自动推荐）</label>
        <HotelPicker
          v-model="hotelName"
          :city="city"
          :level="hotelLevel"
          :nights="Math.max(dayCount - 1, 0)"
          :travelers="Math.max(travelers, 1)"
        />
      </div>

      <div class="chip-block">
        <label class="ios-label">旅行偏好</label>
        <div class="ios-chips">
          <button v-for="item in interestOptions" :key="item"
                  :class="['ios-chip', { 'ios-chip--active': interests.includes(item) }]"
                  @click="toggle(interests, item)">{{ item }}</button>
        </div>
      </div>

      <div class="chip-block">
        <label class="ios-label">额外要求</label>
        <div class="ios-chips">
          <button v-for="item in constraintOptions" :key="item"
                  :class="['ios-chip', { 'ios-chip--active': constraints.includes(item) }]"
                  @click="toggle(constraints, item)">{{ item }}</button>
        </div>
      </div>
    </div>

    <!-- 截图导入与备注 -->
    <div class="ios-card">
      <div class="ios-card__header"><span>📷 截图导入 / 备注</span></div>
      <div class="upload-row">
        <label class="ios-btn ios-btn--ghost file-btn">
          {{ visionLoading ? "识别中..." : "上传聊天截图自动填表" }}
          <input type="file" accept="image/png,image/jpeg,image/webp" :disabled="visionLoading" @change="onScreenshot" />
        </label>
        <span v-if="visionMessage" class="ios-muted">{{ visionMessage }}</span>
      </div>
      <label class="ios-label" style="margin-top: 14px">补充说明（每行一条，会作为约束）</label>
      <textarea v-model="notes" class="ios-textarea" rows="3" placeholder="例如：不想太早起床&#10;第三天想留半天休息" />
    </div>

    <div class="submit-area">
      <button class="ios-btn ios-btn--primary submit-btn" :disabled="loading || visionLoading" @click="submit">
        {{ loading ? "正在生成行程..." : "开始规划" }}
      </button>
      <p class="ios-muted submit-hint">G3 引擎毫秒级返回；G2 会调用 LLM Agent，速度较慢但偏好更灵活。</p>
      <p v-if="error" class="error-text">{{ error }}</p>
    </div>

    <div v-if="loading" class="loading-mask">
      <div class="loading-card">
        <span class="loading-spinner"></span>
        <div class="loading-title">正在为你规划行程…</div>
        <p class="ios-muted">选点 → 校验硬约束 → 计算费用；G3 通常不到 1 秒。</p>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { fetchCities } from '../api/cities'
import { toApiError } from '../api/client'
import { generateTrip, type Engine } from '../api/trip'
import { uploadVision } from '../api/vision'
import HotelPicker from '../components/HotelPicker.vue'
import type { Constraint, TravelRequest } from '../types'

const router = useRouter()
const interestOptions = ['历史', '自然', '美食', '艺术', '夜景', '亲子']
const constraintOptions = ['不早起', '带老人', '亲子', '雨天备选', '预算优先', '不爬山', '每天最多3个景点']
const popularCities = ['北京', '成都', '西安', '杭州', '青岛', '厦门', '长沙', '大理', '重庆', '上海']

const provinces = ref<Record<string, string[]>>({})
const city = ref('北京')
const citySearch = ref('')
const localCities = ref<Set<string>>(new Set())
const localTotal = ref(0)
const originCity = ref('')
const travelers = ref(2)
const hotelLevel = ref<'经济型' | '舒适型' | '豪华型'>('舒适型')
const hotelName = ref('')
const cityCount = computed(() => Object.values(provinces.value).flat().length)
const allCities = computed(() => Object.values(provinces.value).flat())
const filteredProvinces = computed(() => {
  const keyword = citySearch.value.trim()
  if (!keyword) return provinces.value
  const filtered: Record<string, string[]> = {}
  for (const [province, cities] of Object.entries(provinces.value)) {
    const matched = cities.filter((item) => item.includes(keyword))
    if (matched.length) filtered[province] = matched
  }
  return filtered
})
const filteredCityCount = computed(() => Object.values(filteredProvinces.value).flat().length)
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
const visionLoading = ref(false)
const visionMessage = ref('')
const error = ref('')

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

function selectCity(name: string) {
  city.value = name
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

async function submit() {
  error.value = ''
  if (!city.value) {
    error.value = '请先选择目的地城市'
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
  try {
    const response = await generateTrip(buildRequest(), engine.value)
    if (response.trip_id) {
      localStorage.setItem('last_trip_id', String(response.trip_id))
      router.push(`/result/${response.trip_id}`)
    } else error.value = '生成成功但未返回 trip_id'
  } catch (err) {
    error.value = toApiError(err).message
  } finally {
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
    if (!all.includes(city.value) && all.length) city.value = all[0]
  } catch {
    provinces.value = { 北京: ['北京'], 四川: ['成都'] }
    localCities.value = new Set(['北京', '成都'])
    localTotal.value = 2
  }
})
</script>

<style scoped>
.home-page { display: grid; gap: 12px; max-width: 920px; margin: 0 auto; }
.hero { padding: 8px 4px 4px; }
.hero-badges { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 10px; }
.hero-badge { font-size: 11px; background: #eef2ff; color: #4338ca; border-radius: 999px; padding: 3px 10px; font-weight: 600; }
.hero h1 { margin: 0 0 8px; font-size: 26px; font-weight: 700; }
.hero p { margin: 0; color: var(--ios-subtext); font-size: 14px; line-height: 1.6; }
.popular-cities { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; margin-top: 10px; }
.popular-chip { border: 1px solid #e5e7eb; background: #fff; color: #3c3c43; border-radius: 999px; padding: 3px 10px; font-size: 12px; cursor: pointer; }
.popular-chip--active { border-color: var(--ios-blue); color: var(--ios-blue); background: #eff6ff; }
.city-hint { margin: 6px 0 0; font-size: 12px; color: var(--ios-orange); line-height: 1.5; }
.form-grid { display: grid; gap: 12px; }
.form-grid--3 { grid-template-columns: repeat(3, 1fr); }
.chip-block { margin-top: 16px; }
.upload-row { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.file-btn { display: inline-flex; align-items: center; cursor: pointer; position: relative; overflow: hidden; }
.file-btn input { position: absolute; inset: 0; opacity: 0; cursor: pointer; }
.submit-area { text-align: center; padding: 8px 0 24px; }
.submit-btn { width: 100%; max-width: 420px; padding: 14px 32px; font-size: 17px; font-weight: 600; border-radius: 12px; }
.submit-hint { margin-top: 10px; }
.loading-mask { position: fixed; inset: 0; z-index: 200; background: rgba(15, 23, 42, 0.35); backdrop-filter: blur(2px); display: grid; place-items: center; padding: 20px; }
.loading-card { background: #fff; border-radius: 16px; padding: 26px 32px; box-shadow: 0 16px 40px rgba(0, 0, 0, 0.18); text-align: center; display: grid; justify-items: center; gap: 10px; max-width: 340px; }
.loading-title { font-size: 16px; font-weight: 700; }
.loading-spinner { width: 28px; height: 28px; border: 3px solid #e5e7eb; border-top-color: var(--ios-blue); border-radius: 50%; animation: spin 0.8s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
@media (max-width: 768px) {
  .form-grid--3 { grid-template-columns: 1fr; }
  .hero h1 { font-size: 22px; }
}
</style>

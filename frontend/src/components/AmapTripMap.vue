<template>
  <div class="trip-map">
    <!-- 顶部按天筛选与气泡密度控制栏 -->
    <div v-if="validPoints.length" class="map-toolbar">
      <div class="map-days" role="tablist" aria-label="按天筛选地图点位">
        <button
          type="button"
          :class="['map-pill', { 'map-pill--active': selectedDay === 0 }]"
          @click="selectDay(0)"
        >
          全部 <span class="tabular-nums">({{ validPoints.length }})</span>
        </button>
        <button
          v-for="dayNo in dayNumbers"
          :key="dayNo"
          type="button"
          :class="['map-pill', 'tabular-nums', { 'map-pill--active': selectedDay === dayNo }]"
          @click="selectDay(dayNo)"
        >
          第{{ dayNo }}天
        </button>
      </div>

      <div class="map-toolbar__right">
        <button
          v-if="canToggleBubbleDensity"
          type="button"
          class="map-pill map-pill--subtle"
          @click="showAllBubbles = !showAllBubbles"
        >
          {{ showAllBubbles ? '仅看每日重点气泡' : '显示全部照片气泡' }}
        </button>
        <span v-if="useLiveAmap" class="map-mode-badge map-mode-badge--live">高德实时底图</span>
        <span v-else class="map-mode-badge" :title="fallbackHint">示意底图</span>
      </div>
    </div>

    <!-- 空状态 -->
    <div v-if="validPoints.length === 0" class="trip-map__placeholder">
      <strong>暂无可展示点位</strong>
      <span>当前行程里还没有可用的经纬度数据。</span>
    </div>

    <!-- 模式 1：真实高德 JS API 2.0 交互地图（与 zhilv-yuntu-main 同款双层标点 + 照片气泡 + 方向虚线 + InfoWindow） -->
    <div v-else-if="useLiveAmap" class="trip-map__live-wrap">
      <div ref="mapContainer" class="trip-map__canvas"></div>
      <div v-if="scriptLoading" class="map-loading">正在加载高德地图底图…</div>
    </div>

    <!-- 模式 2：未配置 VITE_AMAP_JS_KEY 或加载失败时的同款交互示意底图 -->
    <div v-else class="trip-map__fallback">
      <div class="schematic-stage" @click.self="activePointKey = ''">
        <svg v-if="schematic" class="schematic-svg" viewBox="0 0 600 340" preserveAspectRatio="none" aria-hidden="true">
          <defs>
            <linearGradient id="tripMapLand" x1="0" y1="0" x2="1" y2="1">
              <stop offset="0%" style="stop-color: var(--map-land-a)" />
              <stop offset="55%" style="stop-color: var(--map-land-b)" />
              <stop offset="100%" style="stop-color: var(--map-land-c)" />
            </linearGradient>
            <marker
              id="routeArrow"
              viewBox="0 0 10 10"
              refX="6"
              refY="5"
              markerWidth="6"
              markerHeight="6"
              orient="auto-start-reverse"
            >
              <path d="M 1 1.5 L 8.5 5 L 1 8.5 z" style="fill: var(--map-route)" />
            </marker>
          </defs>
          <rect width="600" height="340" fill="url(#tripMapLand)" />
          <!-- 城市水系与主干道肌理 -->
          <path d="M-20 245 C120 205 195 285 330 238 S535 170 625 208" fill="none" style="stroke: var(--map-water)" stroke-width="22" opacity="0.82" />
          <path d="M55 340 C130 235 165 165 260 30" fill="none" style="stroke: var(--map-road)" stroke-width="10" opacity="0.88" />
          <path d="M320 340 C355 240 435 175 590 88" fill="none" style="stroke: var(--map-road)" stroke-width="8" opacity="0.88" />
          <path d="M0 112 C140 124 260 88 392 126 S528 175 620 142" fill="none" style="stroke: var(--map-road)" stroke-width="7" opacity="0.78" />
          <rect x="26" y="28" width="96" height="58" rx="12" style="fill: var(--map-park)" opacity="0.82" />
          <rect x="468" y="232" width="110" height="72" rx="14" style="fill: var(--map-park)" opacity="0.82" />
          <!-- 带方向箭头的虚线路线 -->
          <line
            v-for="seg in schematic.segments"
            :key="seg.key"
            :x1="seg.x1"
            :y1="seg.y1"
            :x2="seg.x2"
            :y2="seg.y2"
            style="stroke: var(--map-route)"
            stroke-width="2.6"
            stroke-dasharray="9 6"
            stroke-linecap="round"
            opacity="0.86"
            marker-mid="url(#routeArrow)"
            marker-end="url(#routeArrow)"
          />
        </svg>

        <!-- HTML 叠加层：与 zhilv-yuntu-main 一致的 🚩+Dn 标记与右侧照片卡片气泡 -->
        <div v-if="schematic" class="schematic-overlay">
          <div
            v-for="item in schematic.points"
            :key="item.point.key"
            class="schematic-anchor"
            :style="{ left: `${item.leftPct}%`, top: `${item.topPct}%`, zIndex: activePointKey === item.point.key ? 30 : item.showBubble ? 20 : 10 }"
          >
            <button
              type="button"
              class="pin-btn"
              :title="item.point.name"
              @click.stop="toggleActivePoint(item.point.key)"
            >
              <span class="pin-flag" aria-hidden="true">🚩</span>
              <span class="pin-day tabular-nums">D{{ item.point.day }}</span>
            </button>

            <button
              v-if="item.showBubble"
              type="button"
              :class="['photo-bubble', { 'photo-bubble--active': activePointKey === item.point.key }]"
              @click.stop="toggleActivePoint(item.point.key)"
            >
              <span class="photo-bubble__arrow" aria-hidden="true"></span>
              <div class="photo-bubble__thumb">
                <img
                  v-if="item.point.photo && !failedPhotos.has(item.point.key)"
                  :src="item.point.photo"
                  :alt="item.point.name"
                  @error="markPhotoFailed(item.point.key)"
                />
                <span v-else class="photo-bubble__empty">暂无图片</span>
              </div>
              <div class="photo-bubble__name">{{ item.point.name }}</div>
            </button>
          </div>
        </div>

        <!-- 点击标点/气泡后的浮动详情 InfoWindow -->
        <div v-if="activePoint" class="schematic-info" role="dialog" :aria-label="activePoint.name">
          <button type="button" class="schematic-info__close" aria-label="关闭详情" @click="activePointKey = ''">✕</button>
          <div class="schematic-info__head">
            <strong>{{ activePoint.name }}</strong>
            <span class="schematic-info__day tabular-nums">第{{ activePoint.day }}天<template v-if="activePoint.theme"> · {{ activePoint.theme }}</template></span>
          </div>
          <div v-if="activePoint.start || activePoint.rating || activePoint.ticket != null" class="schematic-info__meta tabular-nums">
            <span v-if="activePoint.start">{{ activePoint.start }}–{{ activePoint.end || '' }}</span>
            <span v-if="activePoint.rating">★ {{ activePoint.rating }}</span>
            <span v-if="activePoint.ticket != null">门票 ¥{{ activePoint.ticket }}</span>
          </div>
          <div v-if="activePoint.address" class="schematic-info__addr">{{ activePoint.address }}</div>
        </div>
      </div>

      <div class="map-legend">
        <span class="tabular-nums">共 {{ filteredPoints.length }} 个点位 · 点击旗帜或气泡查看详情</span>
        <span class="map-legend__hint">{{ fallbackHint }}</span>
      </div>

      <div class="fallback-grid">
        <button
          v-for="point in filteredPoints"
          :key="point.key"
          type="button"
          :class="['fallback-item', { 'fallback-item--active': activePointKey === point.key }]"
          @click="toggleActivePoint(point.key)"
        >
          <span class="fallback-day tabular-nums">D{{ point.day }}</span>
          <span class="fallback-name">{{ point.name }}</span>
          <span v-if="point.rating" class="fallback-score tabular-nums">★ {{ point.rating }}</span>
        </button>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useTheme } from '../composables/useTheme'

export interface MapPoint {
  key: string
  day: number
  date?: string
  theme?: string
  name: string
  address?: string
  lat?: number | null
  lon?: number | null
  start?: string
  end?: string
  rating?: number | null
  ticket?: number
  photo?: string
  description?: string
}

const props = defineProps<{ points: MapPoint[] }>()

declare global {
  interface Window {
    AMap?: any
    _AMapSecurityConfig?: { securityJsCode?: string; serviceHost?: string }
  }
}

const { theme } = useTheme()
const amapKey = String(import.meta.env.VITE_AMAP_JS_KEY || '').trim()
const amapSecurityCode = String(import.meta.env.VITE_AMAP_SECURITY_CODE || '').trim()

const mapContainer = ref<HTMLDivElement | null>(null)
const mapInstance = ref<any>(null)
const markerList = ref<any[]>([])
const routeLine = ref<any>(null)
const activeInfoWindow = ref<any>(null)
const scriptLoading = ref(false)
const loadError = ref('')

const selectedDay = ref(0)
const showAllBubbles = ref(false)
const activePointKey = ref('')
const failedPhotos = ref<Set<string>>(new Set())

const validPoints = computed(() =>
  props.points.filter(
    (point) =>
      typeof point.lat === 'number' &&
      typeof point.lon === 'number' &&
      !Number.isNaN(point.lat) &&
      !Number.isNaN(point.lon),
  ),
)

const dayNumbers = computed(() => {
  const unique = Array.from(new Set(validPoints.value.map((point) => point.day)))
  return unique.sort((a, b) => a - b)
})

const filteredPoints = computed(() => {
  const list =
    selectedDay.value === 0
      ? validPoints.value
      : validPoints.value.filter((point) => point.day === selectedDay.value)
  return [...list].sort((a, b) => a.day - b.day)
})

// 每天挑 1 个最具代表性的点（有图 + 高评分优先）作为「每日重点气泡」，确保与 zhilv-yuntu-main 一样清爽不遮挡
const featuredKeys = computed<Set<string>>(() => {
  const byDay = new Map<number, MapPoint[]>()
  for (const point of filteredPoints.value) {
    const arr = byDay.get(point.day) ?? []
    arr.push(point)
    byDay.set(point.day, arr)
  }
  const chosen = new Set<string>()
  for (const group of byDay.values()) {
    const sorted = [...group].sort((a, b) => {
      const photoDiff = Number(Boolean(b.photo)) - Number(Boolean(a.photo))
      if (photoDiff !== 0) return photoDiff
      return (b.rating || 0) - (a.rating || 0)
    })
    if (sorted[0]) chosen.add(sorted[0].key)
  }
  return chosen
})

const canToggleBubbleDensity = computed(
  () => selectedDay.value === 0 && filteredPoints.value.length > dayNumbers.value.length && filteredPoints.value.length > 4,
)

function shouldShowBubble(point: MapPoint): boolean {
  if (selectedDay.value !== 0) return true
  if (filteredPoints.value.length <= 4) return true
  if (showAllBubbles.value) return true
  return featuredKeys.value.has(point.key)
}

const useLiveAmap = computed(() => Boolean(amapKey) && !loadError.value && validPoints.value.length > 0)

const fallbackHint = computed(() => {
  if (loadError.value) return loadError.value
  return '配置 VITE_AMAP_JS_KEY（高德 Web 端 JS API Key）后自动切换高德实时交互底图'
})

const activePoint = computed(() => filteredPoints.value.find((point) => point.key === activePointKey.value) ?? null)

function selectDay(dayNo: number) {
  selectedDay.value = dayNo
  activePointKey.value = ''
}

function toggleActivePoint(key: string) {
  activePointKey.value = activePointKey.value === key ? '' : key
}

function markPhotoFailed(key: string) {
  const next = new Set(failedPhotos.value)
  next.add(key)
  failedPhotos.value = next
}

function escapeHtml(raw: string): string {
  return String(raw)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')
}

// 示意底图坐标布局：预留右侧 26% 宽度给 112px 照片气泡，避免边缘裁切
const schematic = computed(() => {
  const list = filteredPoints.value
  if (!list.length) return null
  const lats = list.map((p) => p.lat as number)
  const lons = list.map((p) => p.lon as number)
  const minLat = Math.min(...lats)
  const maxLat = Math.max(...lats)
  const minLon = Math.min(...lons)
  const maxLon = Math.max(...lons)

  const mapped = list.map((point, index) => {
    let leftPct: number
    let topPct: number
    if (maxLon === minLon) {
      leftPct = list.length === 1 ? 38 : 16 + (index / Math.max(list.length - 1, 1)) * 52
    } else {
      leftPct = 10 + (((point.lon as number) - minLon) / (maxLon - minLon)) * 58
    }
    if (maxLat === minLat) {
      topPct = 52
    } else {
      topPct = 80 - (((point.lat as number) - minLat) / (maxLat - minLat)) * 54
    }
    return {
      point,
      leftPct,
      topPct,
      x: 0,
      y: 0,
      showBubble: shouldShowBubble(point),
    }
  })

  // 当存在远郊离群点导致市区多点挤在角落时，做轻量迭代排斥，保持相对方位的同时防止图标/气泡堆叠
  const minDx = 11
  const minDy = 15
  for (let iter = 0; iter < 8; iter += 1) {
    for (let i = 0; i < mapped.length; i += 1) {
      for (let j = i + 1; j < mapped.length; j += 1) {
        const dx = mapped[j].leftPct - mapped[i].leftPct
        const dy = mapped[j].topPct - mapped[i].topPct
        if (Math.abs(dx) < minDx && Math.abs(dy) < minDy) {
          const pushX = ((dx >= 0 ? 1 : -1) * (minDx - Math.abs(dx))) / 2
          const pushY = ((dy >= 0 ? 1 : -1) * (minDy - Math.abs(dy))) / 2
          mapped[i].leftPct = Math.max(8, Math.min(68, mapped[i].leftPct - pushX))
          mapped[j].leftPct = Math.max(8, Math.min(68, mapped[j].leftPct + pushX))
          mapped[i].topPct = Math.max(20, Math.min(84, mapped[i].topPct - pushY))
          mapped[j].topPct = Math.max(20, Math.min(84, mapped[j].topPct + pushY))
        }
      }
    }
  }
  for (const item of mapped) {
    item.x = (item.leftPct / 100) * 600
    item.y = (item.topPct / 100) * 340
  }

  const segments = mapped.slice(0, -1).map((curr, idx) => {
    const next = mapped[idx + 1]
    return {
      key: `${curr.point.key}->${next.point.key}`,
      x1: curr.x,
      y1: curr.y,
      x2: next.x,
      y2: next.y,
    }
  })

  return { points: mapped, segments }
})

function clearOverlays() {
  if (!mapInstance.value) return
  if (activeInfoWindow.value) {
    activeInfoWindow.value.close?.()
    activeInfoWindow.value = null
  }
  if (markerList.value.length) {
    mapInstance.value.remove(markerList.value)
    markerList.value = []
  }
  if (routeLine.value) {
    mapInstance.value.remove(routeLine.value)
    routeLine.value = null
  }
}

function buildInfoWindowHtml(point: MapPoint, isDark: boolean): string {
  const bg = isDark ? '#1c1c21' : '#ffffff'
  const fg = isDark ? '#f5f5f7' : '#141416'
  const sub = isDark ? '#b4b4c0' : '#4b4b55'
  const muted = isDark ? '#808090' : '#71717e'
  const accent = isDark ? '#9b8cff' : '#5b18d6'
  const border = isDark ? 'rgba(255,255,255,0.12)' : '#e4e4ea'

  const safeName = escapeHtml(point.name)
  const safeTheme = escapeHtml(point.theme || '行程点位')
  const safeAddr = escapeHtml(point.address || '地址待补充')
  const timeText = point.start ? `${escapeHtml(point.start)}–${escapeHtml(point.end || '')}` : ''
  const metaParts = [
    timeText,
    point.rating ? `★ ${point.rating}` : '',
    point.ticket != null ? `¥${point.ticket}` : '',
  ].filter(Boolean)

  const photoHtml = point.photo
    ? `<div style="width:100%;height:92px;border-radius:8px;overflow:hidden;margin-bottom:8px;background:${isDark ? '#141414' : '#f7f7f9'};">
         <img src="${escapeHtml(point.photo)}" alt="${safeName}" style="width:100%;height:100%;object-fit:cover;display:block;" onerror="this.parentElement.style.display='none'" />
       </div>`
    : ''

  return `
    <div style="width:230px;padding:10px 12px;border-radius:12px;background:${bg};color:${fg};border:1px solid ${border};font-family:Inter,-apple-system,BlinkMacSystemFont,'PingFang SC',sans-serif;line-height:1.55;">
      ${photoHtml}
      <div style="font-size:14px;font-weight:700;color:${fg};margin-bottom:3px;">${safeName}</div>
      <div style="font-size:12px;font-weight:600;color:${accent};">第${point.day}天 · ${safeTheme}</div>
      ${metaParts.length ? `<div style="font-size:11px;color:${sub};margin-top:3px;">${metaParts.join(' · ')}</div>` : ''}
      <div style="font-size:11px;color:${muted};margin-top:4px;">${safeAddr}</div>
    </div>
  `
}

function renderOverlays() {
  if (!window.AMap || !mapInstance.value) return
  clearOverlays()

  const list = filteredPoints.value
  if (!list.length) return

  const isDark = theme.value === 'dark'
  const pillBg = isDark ? '#ffffff' : 'linear-gradient(135deg,#5b18d6,#7c3aed)'
  const pillFg = isDark ? '#141414' : '#ffffff'
  const bubbleBg = isDark ? '#1c1c21' : '#ffffff'
  const bubbleFg = isDark ? '#f5f5f7' : '#141416'
  const bubbleBorder = isDark ? 'rgba(255,255,255,0.16)' : '#e4e4ea'
  const thumbEmptyBg = isDark ? '#25252d' : 'linear-gradient(135deg,#f3eeff,#eef2ff)'
  const thumbEmptyFg = isDark ? '#808090' : '#71717e'
  const routeColor = isDark ? '#9b8cff' : '#5b18d6'
  const routeBorder = isDark ? 'rgba(155,140,255,0.28)' : 'rgba(91,24,214,0.22)'

  const bounds: [number, number][] = []
  const routePath: [number, number][] = []

  for (const point of list) {
    const position: [number, number] = [point.lon as number, point.lat as number]
    bounds.push(position)
    routePath.push(position)

    const safeName = escapeHtml(point.name)
    const openInfo = () => {
      if (activeInfoWindow.value) activeInfoWindow.value.close?.()
      const infoWindow = new window.AMap.InfoWindow({
        isCustom: false,
        offset: new window.AMap.Pixel(0, -34),
        content: buildInfoWindowHtml(point, isDark),
      })
      infoWindow.open(mapInstance.value, position)
      activeInfoWindow.value = infoWindow
    }

    // 1. 与 zhilv-yuntu-main 同款的 🚩 + Dn 标记
    const pinMarker = new window.AMap.Marker({
      position,
      title: point.name,
      offset: new window.AMap.Pixel(-12, -28),
      zIndex: 110,
      content: `
        <div style="position:relative;display:flex;flex-direction:column;align-items:center;cursor:pointer;">
          <div style="font-size:21px;line-height:1;filter:drop-shadow(0 2px 4px rgba(0,0,0,0.22));">🚩</div>
          <div style="
            margin-top:2px;
            padding:2px 7px;
            border-radius:999px;
            background:${pillBg};
            color:${pillFg};
            font-size:11px;
            font-weight:700;
            white-space:nowrap;
            box-shadow:0 2px 8px rgba(0,0,0,0.24);
          ">D${point.day}</div>
        </div>
      `,
    })
    pinMarker.on('click', openInfo)
    mapInstance.value.add(pinMarker)
    markerList.value.push(pinMarker)

    // 2. 与 zhilv-yuntu-main 同款的右侧悬浮照片卡片气泡（带左侧指向箭头）
    if (shouldShowBubble(point)) {
      const imgHtml = point.photo
        ? `<img src="${escapeHtml(point.photo)}" alt="${safeName}" style="width:100%;height:100%;object-fit:cover;display:block;" onerror="this.style.display='none';this.nextElementSibling.style.display='grid';" /><div style="display:none;width:100%;height:100%;place-items:center;background:${thumbEmptyBg};color:${thumbEmptyFg};font-size:10px;">暂无图片</div>`
        : `<div style="width:100%;height:100%;display:grid;place-items:center;background:${thumbEmptyBg};color:${thumbEmptyFg};font-size:10px;">暂无图片</div>`

      const bubbleMarker = new window.AMap.Marker({
        position,
        offset: new window.AMap.Pixel(15, -46),
        zIndex: 100,
        content: `
          <div style="
            position:relative;
            width:112px;
            background:${bubbleBg};
            border:1px solid ${bubbleBorder};
            border-radius:10px;
            box-shadow:0 6px 18px rgba(0,0,0,${isDark ? '0.42' : '0.14'});
            overflow:visible;
            cursor:pointer;
            font-family:Inter,-apple-system,BlinkMacSystemFont,'PingFang SC',sans-serif;
          ">
            <div style="width:110px;height:72px;overflow:hidden;border-radius:9px 9px 0 0;background:${thumbEmptyBg};">
              ${imgHtml}
            </div>
            <div style="padding:5px 8px 6px;">
              <div style="font-size:11px;font-weight:600;color:${bubbleFg};line-height:1.3;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${safeName}</div>
            </div>
            <div style="
              position:absolute;
              left:-6px;
              top:30px;
              width:0;
              height:0;
              border-top:5px solid transparent;
              border-bottom:5px solid transparent;
              border-right:6px solid ${bubbleBg};
              filter:drop-shadow(-1px 0 1px rgba(0,0,0,0.12));
            "></div>
          </div>
        `,
      })
      bubbleMarker.on('click', openInfo)
      mapInstance.value.add(bubbleMarker)
      markerList.value.push(bubbleMarker)
    }
  }

  // 3. 与 zhilv-yuntu-main 同款的带方向箭头虚线轨迹
  if (routePath.length >= 2) {
    routeLine.value = new window.AMap.Polyline({
      path: routePath,
      strokeColor: routeColor,
      strokeWeight: 3,
      strokeOpacity: 0.85,
      strokeStyle: 'dashed',
      strokeDasharray: [10, 6],
      lineJoin: 'round',
      lineCap: 'round',
      showDir: true,
      dirColor: '#ffffff',
      dirSize: 8,
      borderWeight: 1,
      borderColor: routeBorder,
      zIndex: 50,
    })
    mapInstance.value.add(routeLine.value)
  }

  if (bounds.length === 1) {
    mapInstance.value.setZoomAndCenter(13, bounds[0])
  } else if (bounds.length > 1) {
    mapInstance.value.setFitView(markerList.value, false, [60, 128, 60, 60])
  }
}

function ensureMapScript(): Promise<void> {
  return new Promise((resolve, reject) => {
    if (window.AMap) {
      resolve()
      return
    }
    if (amapSecurityCode) {
      window._AMapSecurityConfig = { securityJsCode: amapSecurityCode }
    }
    const existing = document.querySelector<HTMLScriptElement>('script[data-amap-loader="true"]')
    if (existing) {
      existing.addEventListener('load', () => resolve(), { once: true })
      existing.addEventListener('error', () => reject(new Error('高德地图脚本加载失败')), { once: true })
      return
    }
    const script = document.createElement('script')
    script.src = `https://webapi.amap.com/maps?v=2.0&key=${encodeURIComponent(amapKey)}`
    script.async = true
    script.defer = true
    script.dataset.amapLoader = 'true'
    script.onload = () => resolve()
    script.onerror = () => reject(new Error('高德地图脚本加载失败'))
    document.head.appendChild(script)
  })
}

async function initMap() {
  if (!amapKey || validPoints.value.length === 0) return
  await nextTick()
  if (!mapContainer.value) return
  if (mapInstance.value) {
    renderOverlays()
    return
  }

  scriptLoading.value = true
  loadError.value = ''
  try {
    await ensureMapScript()
    if (!window.AMap || !mapContainer.value) {
      loadError.value = '高德地图初始化失败，已自动切换示意底图'
      return
    }
    mapInstance.value = new window.AMap.Map(mapContainer.value, {
      zoom: 11,
      resizeEnable: true,
      viewMode: '2D',
      mapStyle: theme.value === 'dark' ? 'amap://styles/dark' : 'amap://styles/whitesmoke',
    })
    renderOverlays()
  } catch {
    loadError.value = '高德实时地图加载失败（请检查 VITE_AMAP_JS_KEY 或网络），已自动切换示意底图'
  } finally {
    scriptLoading.value = false
  }
}

onMounted(() => {
  void initMap()
})

watch([filteredPoints, showAllBubbles], () => {
  if (mapInstance.value) {
    renderOverlays()
  } else if (useLiveAmap.value) {
    void initMap()
  }
})

watch(theme, (next) => {
  if (mapInstance.value) {
    mapInstance.value.setMapStyle?.(next === 'dark' ? 'amap://styles/dark' : 'amap://styles/whitesmoke')
    renderOverlays()
  }
})

onBeforeUnmount(() => {
  clearOverlays()
  if (mapInstance.value) {
    mapInstance.value.destroy?.()
    mapInstance.value = null
  }
})
</script>

<style scoped>
.trip-map {
  display: flex;
  flex-direction: column;
  gap: 12px;
  flex: 1;
  min-height: 360px;
}

/* ==========================================================================
   Top Toolbar (Day Filter & Bubble Density)
   ========================================================================== */
.map-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}

.map-days {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.map-toolbar__right {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.map-pill {
  border: 1px solid var(--border-default);
  background: var(--bg-surface);
  color: var(--text-secondary);
  border-radius: var(--radius-pill);
  padding: 4px 11px;
  font-size: 12px;
  font-weight: 500;
  font-family: inherit;
  cursor: pointer;
  transition: all 0.16s ease;
}

.map-pill:hover {
  border-color: var(--border-strong);
  color: var(--text-primary);
  background: var(--bg-surface-hover);
}

.map-pill--active {
  border-color: var(--color-primary);
  background: var(--color-primary);
  color: var(--color-on-primary);
}

.map-pill--active:hover {
  background: var(--color-primary-hover);
  color: var(--color-on-primary);
}

.map-pill--subtle {
  background: var(--bg-subtle);
}

.map-mode-badge {
  display: inline-flex;
  align-items: center;
  padding: 3px 9px;
  border-radius: var(--radius-pill);
  font-size: 11px;
  font-weight: 600;
  background: var(--bg-subtle);
  color: var(--text-muted);
  border: 1px solid var(--border-subtle);
}

.map-mode-badge--live {
  background: var(--status-success-bg);
  color: var(--status-success-text);
  border-color: var(--status-success-border);
}

/* ==========================================================================
   Live AMap 2.0 Canvas
   ========================================================================== */
.trip-map__live-wrap {
  position: relative;
  flex: 1;
  min-height: 360px;
  border-radius: 14px;
  overflow: hidden;
  border: 1px solid var(--border-default);
}

.trip-map__canvas {
  width: 100%;
  height: 100%;
  min-height: 360px;
}

.map-loading {
  position: absolute;
  inset: 0;
  display: grid;
  place-items: center;
  background: var(--bg-subtle);
  color: var(--text-muted);
  font-size: 13px;
}

.trip-map__placeholder {
  flex: 1;
  min-height: 300px;
  border-radius: 14px;
  border: 1px dashed var(--border-default);
  background: var(--bg-subtle);
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 24px;
  text-align: center;
}

.trip-map__placeholder strong {
  font-size: 15px;
  color: var(--text-primary);
}

.trip-map__placeholder span {
  font-size: 13px;
  color: var(--text-muted);
}

/* ==========================================================================
   Schematic Interactive Fallback (zhilv-yuntu-main visual language)
   ========================================================================== */
.trip-map__fallback {
  display: flex;
  flex-direction: column;
  gap: 10px;
  flex: 1;
}

.schematic-stage {
  position: relative;
  width: 100%;
  height: 340px;
  border-radius: 14px;
  overflow: hidden;
  border: 1px solid var(--border-default);
  background: var(--bg-subtle);
}

.schematic-svg {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  display: block;
}

.schematic-overlay {
  position: absolute;
  inset: 0;
  pointer-events: none;
}

.schematic-anchor {
  position: absolute;
  transform: translate(-50%, -82%);
  pointer-events: auto;
}

.pin-btn {
  display: flex;
  flex-direction: column;
  align-items: center;
  background: transparent;
  border: none;
  padding: 0;
  cursor: pointer;
}

.pin-flag {
  font-size: 20px;
  line-height: 1;
  filter: drop-shadow(0 2px 4px rgba(0, 0, 0, 0.24));
}

.pin-day {
  margin-top: 2px;
  padding: 2px 7px;
  border-radius: var(--radius-pill);
  background: var(--color-primary);
  color: var(--color-on-primary);
  font-size: 11px;
  font-weight: 700;
  line-height: 1.25;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.2);
}

.photo-bubble {
  position: absolute;
  left: calc(100% + 10px);
  top: -12px;
  width: 112px;
  padding: 0;
  border: 1px solid var(--border-default);
  border-radius: 10px;
  background: var(--bg-surface);
  box-shadow: var(--shadow-card-hover);
  cursor: pointer;
  text-align: left;
  transition: transform 0.16s ease, border-color 0.16s ease;
}

.photo-bubble:hover,
.photo-bubble--active {
  border-color: var(--color-accent);
  transform: translateY(-2px);
}

.photo-bubble__arrow {
  position: absolute;
  left: -6px;
  top: 28px;
  width: 0;
  height: 0;
  border-top: 5px solid transparent;
  border-bottom: 5px solid transparent;
  border-right: 6px solid var(--bg-surface);
  filter: drop-shadow(-1px 0 1px rgba(0, 0, 0, 0.12));
}

.photo-bubble__thumb {
  width: 110px;
  height: 68px;
  overflow: hidden;
  border-radius: 9px 9px 0 0;
  background: var(--bg-subtle);
}

.photo-bubble__thumb img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}

.photo-bubble__empty {
  width: 100%;
  height: 100%;
  display: grid;
  place-items: center;
  font-size: 10px;
  color: var(--text-muted);
}

.photo-bubble__name {
  padding: 5px 8px 6px;
  font-size: 11px;
  font-weight: 600;
  color: var(--text-primary);
  line-height: 1.3;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.schematic-info {
  position: absolute;
  left: 12px;
  bottom: 12px;
  z-index: 40;
  width: min(270px, calc(100% - 24px));
  padding: 12px 14px;
  border-radius: 12px;
  background: var(--bg-surface);
  border: 1px solid var(--border-strong);
  box-shadow: var(--shadow-elevated);
}

.schematic-info__close {
  position: absolute;
  top: 8px;
  right: 8px;
  width: 22px;
  height: 22px;
  border: none;
  border-radius: 999px;
  background: var(--bg-subtle);
  color: var(--text-muted);
  font-size: 11px;
  cursor: pointer;
}

.schematic-info__head {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding-right: 22px;
}

.schematic-info__head strong {
  font-size: 14px;
  color: var(--text-primary);
}

.schematic-info__day {
  font-size: 12px;
  font-weight: 600;
  color: var(--color-accent);
}

.schematic-info__meta {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 6px;
  font-size: 11px;
  color: var(--text-secondary);
}

.schematic-info__addr {
  margin-top: 4px;
  font-size: 11px;
  line-height: 1.5;
  color: var(--text-muted);
}

.map-legend {
  display: flex;
  justify-content: space-between;
  gap: 8px 14px;
  flex-wrap: wrap;
  font-size: 12px;
  color: var(--text-muted);
}

.map-legend__hint {
  font-size: 11px;
  color: var(--text-muted);
}

.fallback-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(175px, 1fr));
  gap: 8px;
}

.fallback-item {
  display: flex;
  align-items: center;
  gap: 8px;
  background: var(--bg-subtle);
  border: 1px solid var(--border-subtle);
  border-radius: 10px;
  padding: 8px 10px;
  font-size: 13px;
  color: var(--text-primary);
  font-family: inherit;
  text-align: left;
  cursor: pointer;
  transition: border-color 0.15s ease, background-color 0.15s ease;
}

.fallback-item:hover {
  border-color: var(--border-strong);
  background: var(--bg-surface-hover);
}

.fallback-item--active {
  border-color: var(--color-accent);
  background: var(--color-accent-soft);
}

.fallback-day {
  background: var(--color-primary);
  color: var(--color-on-primary);
  border-radius: 6px;
  padding: 2px 6px;
  font-size: 11px;
  font-weight: 700;
}

.fallback-name {
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.fallback-score {
  color: var(--status-warning-text);
  font-size: 12px;
}
</style>

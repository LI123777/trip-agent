<template>
  <div class="trip-map">
    <div v-if="mapReady" ref="mapContainer" class="trip-map__canvas"></div>
    <div v-else class="trip-map__fallback">
      <svg v-if="mapGeometry" class="fake-map" viewBox="0 0 600 240" preserveAspectRatio="none">
        <defs>
          <linearGradient id="mapBg" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" style="stop-color: var(--map-land-a)" />
            <stop offset="55%" style="stop-color: var(--map-land-b)" />
            <stop offset="100%" style="stop-color: var(--map-land-c)" />
          </linearGradient>
        </defs>
        <rect width="600" height="240" fill="url(#mapBg)" rx="12" />
        <path d="M-20 170 C120 140 190 205 320 170 S540 120 620 150" fill="none" style="stroke: var(--map-water)" stroke-width="16" opacity="0.85" />
        <path d="M40 240 C110 170 140 120 230 40" fill="none" style="stroke: var(--map-road)" stroke-width="9" opacity="0.9" />
        <path d="M320 240 C340 170 420 130 590 70" fill="none" style="stroke: var(--map-road)" stroke-width="7" opacity="0.9" />
        <path d="M0 80 C120 90 250 60 380 90 S520 130 620 105" fill="none" style="stroke: var(--map-road)" stroke-width="6" opacity="0.8" />
        <rect x="30" y="24" width="90" height="48" rx="8" style="fill: var(--map-park)" opacity="0.85" />
        <rect x="470" y="150" width="100" height="60" rx="10" style="fill: var(--map-park)" opacity="0.85" />
        <polyline :points="mapGeometry.route" fill="none" style="stroke: var(--map-route)" stroke-width="2.5" stroke-dasharray="6 5" opacity="0.82" />
        <g v-for="point in mapGeometry.photoPoints" :key="'photo-' + point.key">
          <rect :x="point.x - 26" :y="point.y - 58" width="52" height="38" rx="8" style="fill: var(--bg-surface); stroke: var(--border-default)" stroke-width="1" />
          <image :href="point.photo" :x="point.x - 23" :y="point.y - 55" width="46" height="32" preserveAspectRatio="xMidYMid slice" style="clip-path: inset(0 round 6px)" />
        </g>
        <g v-for="point in mapGeometry.points" :key="point.key">
          <circle :cx="point.x" :cy="point.y" r="11" style="fill: var(--map-pin-bg); stroke: var(--map-pin-stroke)" stroke-width="2.5" />
          <text :x="point.x" :y="point.y + 4" text-anchor="middle" font-size="10" style="fill: var(--color-on-primary)" font-weight="700">D{{ point.day }}</text>
          <text v-if="!point.photo" :x="point.x" :y="point.y - 16" text-anchor="middle" font-size="9" style="fill: var(--map-label)" font-weight="600">{{ point.name.slice(0, 8) }}</text>
        </g>
      </svg>
      <div class="map-legend tabular-nums">
        <span>共 {{ points.length }} 个点位</span>
        <span>行程空间分布示意</span>
      </div>
      <div class="fallback-grid">
        <div v-for="point in points" :key="point.key" class="fallback-item">
          <span class="fallback-day tabular-nums">D{{ point.day }}</span>
          <span class="fallback-name">{{ point.name }}</span>
          <span v-if="point.rating" class="fallback-score tabular-nums">★ {{ point.rating }}</span>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useTheme } from '../composables/useTheme'

export interface MapPoint {
  key: string
  day: number
  name: string
  lat?: number | null
  lon?: number | null
  rating?: number | null
  photo?: string
}

const props = defineProps<{ points: MapPoint[] }>()

declare global {
  interface Window { AMap?: any }
}

const { theme } = useTheme()
const amapKey = import.meta.env.VITE_AMAP_JS_KEY as string | undefined
const mapContainer = ref<HTMLDivElement | null>(null)
const mapInstance = ref<any>(null)
const markers = ref<any[]>([])
const mapReady = ref(false)
const fallbackHint = ref('未配置 VITE_AMAP_JS_KEY（高德 JS API Key），显示点位列表；配置后自动切换为地图。')

const validPoints = computed(() =>
  props.points.filter((point) => typeof point.lat === 'number' && typeof point.lon === 'number'),
)

const mapGeometry = computed(() => {
  const points = validPoints.value
  if (!points.length) return null
  const lats = points.map((point) => point.lat as number)
  const lons = points.map((point) => point.lon as number)
  const minLat = Math.min(...lats)
  const maxLat = Math.max(...lats)
  const minLon = Math.min(...lons)
  const maxLon = Math.max(...lons)
  const mapX = (lon: number) => {
    if (maxLon === minLon) return 300
    return 40 + ((lon - minLon) / (maxLon - minLon)) * 520
  }
  const mapY = (lat: number) => {
    if (maxLat === minLat) return 120
    return 200 - ((lat - minLat) / (maxLat - minLat)) * 160
  }
  const mapped = points.map((point) => ({
    key: point.key,
    day: point.day,
    name: point.name,
    photo: point.photo || '',
    x: mapX(point.lon as number),
    y: mapY(point.lat as number),
  }))
  return {
    points: mapped,
    photoPoints: mapped.filter((point) => point.photo).slice(0, 6),
    route: mapped.map((point) => `${point.x},${point.y}`).join(' '),
  }
})

function clearMarkers() {
  if (!mapInstance.value) return
  markers.value.forEach((marker) => mapInstance.value.remove(marker))
  markers.value = []
}

function render() {
  if (!window.AMap || !mapInstance.value) return
  clearMarkers()
  const positions: [number, number][] = []
  const isDark = theme.value === 'dark'
  const pillBg = isDark ? '#ffffff' : '#5b18d6'
  const pillFg = isDark ? '#141414' : '#ffffff'
  const cardBg = isDark ? '#1c1c21' : '#ffffff'
  const cardFg = isDark ? '#f5f5f7' : '#141416'
  for (const point of validPoints.value) {
    const position: [number, number] = [point.lon as number, point.lat as number]
    positions.push(position)
    const marker = new window.AMap.Marker({
      position,
      title: point.name,
      content: point.photo
        ? `<div style="background:${cardBg};padding:3px;border-radius:10px;box-shadow:0 4px 12px rgba(0,0,0,.22);width:74px;">
             <img src="${point.photo}" alt="" style="width:68px;height:42px;object-fit:cover;border-radius:7px;display:block;" />
             <div style="font-size:10px;color:${cardFg};font-weight:600;text-align:center;line-height:1.6;">D${point.day} ${point.name.slice(0, 6)}</div>
           </div>`
        : `<div style="padding:3px 9px;border-radius:999px;background:${pillBg};color:${pillFg};font-size:11px;font-weight:600;white-space:nowrap;">D${point.day} ${point.name}</div>`,
      offset: new window.AMap.Pixel(-20, -12),
    })
    mapInstance.value.add(marker)
    markers.value.push(marker)
  }
  if (positions.length > 1) mapInstance.value.setFitView(markers.value, false, [60, 60, 60, 60])
  else if (positions.length === 1) mapInstance.value.setZoomAndCenter(12, positions[0])
}

function loadScript(): Promise<void> {
  return new Promise((resolve, reject) => {
    if (window.AMap) { resolve(); return }
    const existing = document.querySelector<HTMLScriptElement>('script[data-amap-loader="true"]')
    if (existing) {
      existing.addEventListener('load', () => resolve(), { once: true })
      existing.addEventListener('error', () => reject(new Error('amap script error')), { once: true })
      return
    }
    const script = document.createElement('script')
    script.src = `https://webapi.amap.com/maps?v=2.0&key=${amapKey}`
    script.async = true
    script.onload = () => resolve()
    script.onerror = () => reject(new Error('amap script error'))
    script.dataset.amapLoader = 'true'
    document.head.appendChild(script)
  })
}

onMounted(async () => {
  if (!amapKey || !mapContainer.value || validPoints.value.length === 0) return
  try {
    await loadScript()
    mapInstance.value = new window.AMap.Map(mapContainer.value, {
      zoom: 11,
      resizeEnable: true,
      viewMode: '2D',
      mapStyle: theme.value === 'dark' ? 'amap://styles/dark' : 'amap://styles/whitesmoke',
    })
    mapReady.value = true
    render()
  } catch {
    mapReady.value = false
    fallbackHint.value = '地图加载失败，显示点位列表。'
  }
})

watch(validPoints, () => { if (mapInstance.value) render() })
watch(theme, (next) => {
  if (mapInstance.value) {
    mapInstance.value.setMapStyle?.(next === 'dark' ? 'amap://styles/dark' : 'amap://styles/whitesmoke')
    render()
  }
})
onBeforeUnmount(() => { mapInstance.value?.destroy?.(); mapInstance.value = null })
</script>

<style scoped>
.trip-map {
  min-height: 260px;
}

.trip-map__canvas {
  width: 100%;
  height: 320px;
  border-radius: 12px;
  overflow: hidden;
  border: 1px solid var(--border-subtle);
}

.fake-map {
  width: 100%;
  height: 240px;
  border-radius: 12px;
  display: block;
  border: 1px solid var(--border-subtle);
}

.map-legend {
  display: flex;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  margin: 10px 2px;
  font-size: 12px;
  color: var(--text-muted);
}

.trip-map__fallback {
  padding: 10px;
  border-radius: 14px;
  background: var(--bg-subtle);
  border: 1px solid var(--border-subtle);
}

.fallback-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(185px, 1fr));
  gap: 8px;
}

.fallback-item {
  display: flex;
  align-items: center;
  gap: 8px;
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  border-radius: 10px;
  padding: 8px 10px;
  font-size: 13px;
  color: var(--text-primary);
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

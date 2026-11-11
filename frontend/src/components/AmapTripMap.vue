<template>
  <div class="trip-map">
    <div v-if="mapReady" ref="mapContainer" class="trip-map__canvas"></div>
    <div v-else class="trip-map__fallback">
      <svg v-if="mapGeometry" class="fake-map" viewBox="0 0 600 240" preserveAspectRatio="none">
        <defs>
          <linearGradient id="mapBg" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stop-color="#eef5e9" />
            <stop offset="55%" stop-color="#e7f0f8" />
            <stop offset="100%" stop-color="#f3edff" />
          </linearGradient>
        </defs>
        <rect width="600" height="240" fill="url(#mapBg)" rx="12" />
        <path d="M-20 170 C120 140 190 205 320 170 S540 120 620 150" fill="none" stroke="#c7e3f5" stroke-width="16" opacity="0.8" />
        <path d="M40 240 C110 170 140 120 230 40" fill="none" stroke="#ffffff" stroke-width="9" opacity="0.9" />
        <path d="M320 240 C340 170 420 130 590 70" fill="none" stroke="#ffffff" stroke-width="7" opacity="0.9" />
        <path d="M0 80 C120 90 250 60 380 90 S520 130 620 105" fill="none" stroke="#ffffff" stroke-width="6" opacity="0.8" />
        <rect x="30" y="24" width="90" height="48" rx="8" fill="#d8ebcf" opacity="0.8" />
        <rect x="470" y="150" width="100" height="60" rx="10" fill="#d8ebcf" opacity="0.8" />
        <polyline :points="mapGeometry.route" fill="none" stroke="#7a66df" stroke-width="3" stroke-dasharray="6 5" opacity="0.75" />
        <g v-for="point in mapGeometry.photoPoints" :key="'photo-' + point.key">
          <rect :x="point.x - 26" :y="point.y - 58" width="52" height="38" rx="8" fill="#fff" stroke="#e8e1ff" stroke-width="1" />
          <image :href="point.photo" :x="point.x - 23" :y="point.y - 55" width="46" height="32" preserveAspectRatio="xMidYMid slice" style="clip-path: inset(0 round 6px)" />
        </g>
        <g v-for="point in mapGeometry.points" :key="point.key">
          <circle :cx="point.x" :cy="point.y" r="11" fill="#7a66df" stroke="#fff" stroke-width="3" />
          <text :x="point.x" :y="point.y + 4" text-anchor="middle" font-size="10" fill="#fff" font-weight="700">D{{ point.day }}</text>
          <text v-if="!point.photo" :x="point.x" :y="point.y - 16" text-anchor="middle" font-size="9" fill="#5b4bb8">{{ point.name.slice(0, 8) }}</text>
        </g>
      </svg>
      <div class="map-legend">
        <span>共 {{ points.length }} 个点位</span>
        <span>示意图 · 配置 VITE_AMAP_JS_KEY 可显示真实地图</span>
      </div>
      <div class="fallback-grid">
        <div v-for="point in points" :key="point.key" class="fallback-item">
          <span class="fallback-day">D{{ point.day }}</span>
          <span class="fallback-name">{{ point.name }}</span>
          <span class="fallback-score" v-if="point.rating">⭐ {{ point.rating }}</span>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'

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
  for (const point of validPoints.value) {
    const position: [number, number] = [point.lon as number, point.lat as number]
    positions.push(position)
    const marker = new window.AMap.Marker({
      position,
      title: point.name,
      content: point.photo
        ? `<div style="background:#fff;padding:3px;border-radius:9px;box-shadow:0 3px 10px rgba(60,40,120,.22);width:72px;">
             <img src="${point.photo}" alt="" style="width:66px;height:42px;object-fit:cover;border-radius:7px;display:block;" />
             <div style="font-size:10px;color:#5b4bb8;text-align:center;line-height:1.6;">D${point.day} ${point.name.slice(0, 6)}</div>
           </div>`
        : `<div style="padding:2px 8px;border-radius:999px;background:#7a66df;color:#fff;font-size:11px;font-weight:600;white-space:nowrap;">D${point.day} ${point.name}</div>`,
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
      zoom: 11, resizeEnable: true, viewMode: '2D', mapStyle: 'amap://styles/whitesmoke',
    })
    mapReady.value = true
    render()
  } catch {
    mapReady.value = false
    fallbackHint.value = '地图加载失败，显示点位列表。'
  }
})

watch(validPoints, () => { if (mapInstance.value) render() })
onBeforeUnmount(() => { mapInstance.value?.destroy?.(); mapInstance.value = null })
</script>

<style scoped>
.trip-map { min-height: 260px; }
.trip-map__canvas { width: 100%; height: 320px; border-radius: 10px; overflow: hidden; }
.fake-map { width: 100%; height: 240px; border-radius: 12px; display: block; border: 1px solid #eee9ff; }
.map-legend { display: flex; justify-content: space-between; gap: 10px; flex-wrap: wrap; margin: 8px 2px; font-size: 11px; color: var(--ios-subtext); }
.trip-map__fallback {
  padding: 6px; border-radius: 12px;
  background: linear-gradient(135deg, rgba(129, 179, 255, 0.10), rgba(137, 108, 230, 0.08));
}
.fallback-title { font-size: 13px; font-weight: 600; color: #3c3c43; margin-bottom: 10px; }
.fallback-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 8px; }
.fallback-item { display: flex; align-items: center; gap: 8px; background: #fff; border-radius: 8px; padding: 8px 10px; font-size: 13px; }
.fallback-day { background: var(--ios-blue); color: #fff; border-radius: 6px; padding: 1px 6px; font-size: 11px; font-weight: 700; }
.fallback-name { flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.fallback-score { color: var(--ios-subtext); font-size: 12px; }
</style>

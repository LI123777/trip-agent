<template>
  <div class="trip-map">
    <div v-if="mapReady" ref="mapContainer" class="trip-map__canvas"></div>
    <div v-else class="trip-map__fallback">
      <div class="fallback-title">行程点位</div>
      <div class="fallback-grid">
        <div v-for="point in points" :key="point.key" class="fallback-item">
          <span class="fallback-day">D{{ point.day }}</span>
          <span class="fallback-name">{{ point.name }}</span>
          <span class="fallback-score" v-if="point.rating">⭐ {{ point.rating }}</span>
        </div>
      </div>
      <p class="ios-muted" style="margin: 12px 0 0">{{ fallbackHint }}</p>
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
      content: `<div style="padding:2px 8px;border-radius:999px;background:#007aff;color:#fff;font-size:11px;font-weight:600;white-space:nowrap;">D${point.day} ${point.name}</div>`,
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
.trip-map__fallback {
  padding: 14px; border-radius: 10px;
  background: linear-gradient(135deg, rgba(129, 179, 255, 0.16), rgba(137, 108, 230, 0.12));
}
.fallback-title { font-size: 13px; font-weight: 600; color: #3c3c43; margin-bottom: 10px; }
.fallback-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 8px; }
.fallback-item { display: flex; align-items: center; gap: 8px; background: #fff; border-radius: 8px; padding: 8px 10px; font-size: 13px; }
.fallback-day { background: var(--ios-blue); color: #fff; border-radius: 6px; padding: 1px 6px; font-size: 11px; font-weight: 700; }
.fallback-name { flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.fallback-score { color: var(--ios-subtext); font-size: 12px; }
</style>

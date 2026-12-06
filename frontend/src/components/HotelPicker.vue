<template>
  <div class="hotel-picker">
    <div v-if="loading" class="picker-loading">
      <span class="spinner"></span> 正在查询 {{ city }} 的酒店…
    </div>
    <template v-else-if="hotels.length">
      <select :value="modelValue || ''" class="ios-select" @change="onChange">
        <option value="">自动推荐（市中心优先）</option>
        <option v-for="hotel in hotels" :key="hotel.id || hotel.name" :value="hotel.name">
          {{ hotel.name }} · ★{{ hotel.rating ?? '-' }} · ¥{{ hotel.price_per_night }}/晚
        </option>
      </select>

      <div v-if="selectedHotel" class="hotel-preview">
        <div class="hotel-preview__head">
          <span class="hotel-preview__name">{{ selectedHotel.name }}</span>
          <span :class="['level-tag', `level-tag--${selectedHotel.level}`]">{{ selectedHotel.level }}</span>
        </div>
        <div class="hotel-preview__meta tabular-nums">
          <span v-if="selectedHotel.rating">★ {{ selectedHotel.rating }}</span>
          <span>{{ selectedHotel.price_per_night }} 元/晚</span>
          <span>{{ selectedHotel.nights }} 晚 × {{ selectedHotel.rooms }} 间 ≈ ¥{{ selectedHotel.total }}</span>
          <span v-if="selectedHotel.distance_km != null">距市中心 {{ selectedHotel.distance_km }}km</span>
        </div>
        <div v-if="selectedHotel.address" class="hotel-preview__address">{{ selectedHotel.address }}</div>
      </div>
      <p v-else class="ios-muted picker-hint">未选具体酒店，将自动使用评分最高的推荐酒店。</p>
    </template>
    <p v-else-if="error" class="ios-muted">{{ error }}</p>
    <p v-else class="ios-muted">该城市暂无酒店名录，将使用档次估算。</p>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { toApiError } from '../api/client'
import { fetchHotels, type HotelOption } from '../api/hotels'

const props = defineProps<{
  city: string
  level: string
  nights: number
  travelers: number
  modelValue?: string | null
}>()

const emit = defineEmits<{ 'update:modelValue': [value: string] }>()

const hotels = ref<HotelOption[]>([])
const recommended = ref<HotelOption | null>(null)
const loading = ref(false)
const error = ref('')

const selectedHotel = computed(() => {
  if (props.modelValue) {
    return hotels.value.find((hotel) => hotel.name === props.modelValue) ?? recommended.value
  }
  return recommended.value
})

function onChange(event: Event) {
  const value = (event.target as HTMLSelectElement).value
  emit('update:modelValue', value)
}

let timer: ReturnType<typeof setTimeout> | undefined
watch(
  () => [props.city, props.level, props.nights, props.travelers],
  () => {
    if (timer) clearTimeout(timer)
    timer = setTimeout(load, 200)
  },
  { immediate: true },
)

async function load() {
  if (!props.city) return
  loading.value = true
  error.value = ''
  try {
    const catalog = await fetchHotels(props.city, props.level, Math.max(props.nights, 0), props.travelers, props.modelValue ?? undefined)
    hotels.value = catalog.hotels
    recommended.value = catalog.recommended
  } catch (err) {
    hotels.value = []
    recommended.value = null
    error.value = `酒店加载失败：${toApiError(err).message}`
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.hotel-picker {
  display: grid;
  gap: 10px;
}

.picker-loading {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  color: var(--text-muted);
}

.picker-hint {
  margin: 0;
}

.hotel-preview {
  border: 1px solid var(--border-subtle);
  border-radius: 12px;
  padding: 12px 14px;
  background: var(--bg-subtle);
  display: grid;
  gap: 6px;
}

.hotel-preview__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.hotel-preview__name {
  font-size: 14px;
  font-weight: 600;
  color: var(--text-primary);
}

.hotel-preview__meta {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  font-size: 12px;
  color: var(--text-secondary);
}

.hotel-preview__address {
  font-size: 12px;
  color: var(--text-muted);
}

.level-tag {
  font-size: 11px;
  padding: 2px 8px;
  border-radius: 999px;
  font-weight: 600;
  white-space: nowrap;
  border: 1px solid transparent;
}

.level-tag--经济型 {
  background: var(--status-info-bg);
  color: var(--status-info-text);
  border-color: var(--status-info-border);
}

.level-tag--舒适型 {
  background: var(--status-success-bg);
  color: var(--status-success-text);
  border-color: var(--status-success-border);
}

.level-tag--豪华型 {
  background: var(--status-warning-bg);
  color: var(--status-warning-text);
  border-color: var(--status-warning-border);
}

.spinner {
  width: 14px;
  height: 14px;
  border: 2px solid var(--border-default);
  border-top-color: var(--color-accent);
  border-radius: 50%;
  animation: spin 0.8s linear infinite;
  display: inline-block;
}

@keyframes spin {
  to { transform: rotate(360deg); }
}
</style>

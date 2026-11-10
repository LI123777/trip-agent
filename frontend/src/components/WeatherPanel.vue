<template>
  <div>
    <div v-if="loading" class="ios-muted">天气加载中...</div>
    <div v-else-if="error" class="ios-muted">{{ error }}</div>
    <div v-else-if="days.length" class="weather-grid">
      <div v-for="day in days" :key="day.date" class="weather-item">
        <div class="weather-date">{{ shortDate(day.date) }}</div>
        <div class="weather-temp">{{ formatTemp(day.temp_min) }}° / {{ formatTemp(day.temp_max) }}°</div>
        <div class="weather-desc">{{ day.condition || '未知' }}</div>
      </div>
    </div>
    <div v-else class="ios-muted">暂无天气信息</div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { fetchWeather, type WeatherDay } from '../api/weather'

const props = defineProps<{ city: string }>()
const days = ref<WeatherDay[]>([])
const loading = ref(true)
const error = ref('')

function shortDate(value?: string): string {
  if (!value) return '待定'
  const dateOnly = value.slice(0, 10)
  const parts = dateOnly.split('-')
  return parts.length === 3 ? `${parts[1]}-${parts[2]}` : value
}

function formatTemp(value?: number): string {
  return value == null ? '-' : String(Math.round(value))
}

onMounted(async () => {
  try {
    const result = await fetchWeather(props.city)
    if (result.ok && result.data?.days) days.value = result.data.days.slice(0, 5)
    else error.value = '天气暂不可用'
  } catch {
    error.value = '天气加载失败'
  } finally {
    loading.value = false
  }
})
</script>

<style scoped>
.weather-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(110px, 1fr)); gap: 8px; }
.weather-item { padding: 10px 12px; border-radius: 10px; background: #f2f2f7; display: grid; gap: 4px; }
.weather-date { font-size: 12px; font-weight: 600; color: #3c3c43; }
.weather-temp { font-size: 16px; font-weight: 700; color: var(--ios-blue); }
.weather-desc { font-size: 12px; color: #636366; }
</style>

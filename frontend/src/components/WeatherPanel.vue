<template>
  <div class="weather-wrap">
    <div v-if="loading" class="weather-empty">天气加载中…</div>
    <div v-else-if="error" class="weather-empty">{{ error }}</div>
    <div v-else-if="days.length" class="weather-list">
      <div v-for="day in days" :key="day.date" class="weather-row">
        <div class="weather-date">
          <strong class="tabular-nums">{{ monthDay(day.date) }}</strong>
          <span>{{ weekday(day.date) }}</span>
        </div>
        <div class="weather-cond">{{ day.condition || '未知天气' }}</div>
        <div class="weather-temp tabular-nums">
          <strong>{{ formatTemp(day.temp_max) }}°</strong>
          <span> / {{ formatTemp(day.temp_min) }}°</span>
        </div>
      </div>
    </div>
    <div v-else class="weather-empty">暂无天气信息</div>
    <p class="weather-source">数据来源：和风天气 QWeather</p>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { fetchWeather, type WeatherDay } from '../api/weather'

const props = defineProps<{ city: string }>()
const days = ref<WeatherDay[]>([])
const loading = ref(true)
const error = ref('')

function pad(value: number) { return String(value).padStart(2, '0') }

function parseDate(value?: string): Date | null {
  if (!value) return null
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? null : date
}

function monthDay(value?: string): string {
  const date = parseDate(value)
  if (!date) return value?.slice(0, 10) ?? '待定'
  return `${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
}

function weekday(value?: string): string {
  const date = parseDate(value)
  if (!date) return ''
  return '周' + '日一二三四五六'[date.getDay()]
}

function formatTemp(value?: number): string {
  return value == null ? '-' : String(Math.round(value))
}

onMounted(async () => {
  try {
    const result = await fetchWeather(props.city)
    if (result.ok && result.data?.days) days.value = result.data.days.slice(0, 5)
    else error.value = '天气暂不可用，请稍后刷新'
  } catch {
    error.value = '天气加载失败，请稍后刷新'
  } finally {
    loading.value = false
  }
})
</script>

<style scoped>
.weather-wrap {
  display: grid;
  gap: 10px;
}

.weather-list {
  display: grid;
  gap: 8px;
}

.weather-row {
  display: grid;
  grid-template-columns: 88px 1fr auto;
  align-items: center;
  gap: 12px;
  padding: 12px 14px;
  border-radius: 12px;
  background: var(--bg-subtle);
  border: 1px solid var(--border-subtle);
}

.weather-date {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.weather-date strong {
  font-size: 14px;
  font-weight: 600;
  color: var(--text-primary);
}

.weather-date span {
  font-size: 11px;
  color: var(--text-muted);
}

.weather-cond {
  font-size: 13px;
  color: var(--text-secondary);
}

.weather-temp {
  font-size: 13px;
  color: var(--text-muted);
  white-space: nowrap;
}

.weather-temp strong {
  font-size: 18px;
  font-weight: 700;
  color: var(--text-primary);
}

.weather-empty {
  padding: 28px 0;
  text-align: center;
  font-size: 13px;
  color: var(--text-muted);
}

.weather-source {
  margin: 2px 0 0;
  text-align: right;
  font-size: 11px;
  color: var(--text-muted);
}
</style>

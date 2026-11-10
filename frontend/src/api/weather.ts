import { client } from './client'

export interface WeatherDay {
  date?: string
  condition?: string
  temp_min?: number
  temp_max?: number
  humidity?: number
  precip?: number
}

export interface WeatherResult {
  ok: boolean
  data?: { city?: string; days?: WeatherDay[]; attributions?: string[] }
  error?: unknown
}

export async function fetchWeather(city: string): Promise<WeatherResult> {
  const { data } = await client.get<WeatherResult>('/weather', { params: { city } })
  return data
}

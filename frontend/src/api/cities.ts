import { client } from './client'

export interface CityItem {
  province: string
  city: string
  adcode: string
  local_data: boolean
  poi_count: number
  hotel_count: number
  categories: Record<string, number>
}

export interface CityCatalog {
  total: number
  local_total: number
  provinces: Record<string, string[]>
  cities: CityItem[]
}

export async function fetchCities(): Promise<CityCatalog> {
  const { data } = await client.get<CityCatalog>('/cities')
  return data
}

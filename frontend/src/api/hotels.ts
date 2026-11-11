import { client } from './client'

export interface HotelOption {
  id?: string
  name: string
  level: '经济型' | '舒适型' | '豪华型'
  keytag?: string
  rating?: number | null
  address?: string
  tel?: string
  lat?: number | null
  lon?: number | null
  distance_km?: number | null
  photo?: string
  price_per_night: number
  rooms: number
  nights: number
  total: number
  source?: string
  source_label?: string
}

export interface HotelCatalog {
  city: string
  level: string
  nights: number
  guests: number
  rooms: number
  hotels: HotelOption[]
  recommended: HotelOption | null
  source: string
  source_label: string
  note?: string
}

export async function fetchHotels(
  city: string,
  level: string,
  nights: number,
  travelers: number,
  hotelName?: string,
): Promise<HotelCatalog> {
  const { data } = await client.get<HotelCatalog>('/hotels', {
    params: { city, level, nights, travelers, hotel_name: hotelName || undefined },
  })
  return data
}

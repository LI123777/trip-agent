import { client } from './client'
import type { TripSummary } from '../types'

export async function listTrips(): Promise<TripSummary[]> {
  const { data } = await client.get<TripSummary[]>('/trips')
  return data
}

export async function deleteTrip(id: number): Promise<void> {
  await client.delete('/trip/' + id)
}

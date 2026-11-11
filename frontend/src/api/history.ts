import { client } from './client'
import type { TripSummary } from '../types'

export interface BatchDeleteResult {
  ok: boolean
  deleted: number
  not_found: number[]
}

export async function listTrips(): Promise<TripSummary[]> {
  const { data } = await client.get<TripSummary[]>('/trips', { params: { page: 1, size: 100 } })
  return data
}

export async function deleteTrip(id: number): Promise<void> {
  await client.delete('/trip/' + id)
}

export async function deleteTrips(ids: number[]): Promise<BatchDeleteResult> {
  const { data } = await client.post<BatchDeleteResult>('/trips/batch-delete', { ids })
  return data
}

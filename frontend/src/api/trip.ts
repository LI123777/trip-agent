import { client } from './client'
import type { GenerateResponse, TravelRequest, TripDetail } from '../types'

export type Engine = 'g3' | 'g2' | 'g2c' | 'agent'

export async function generateTrip(request: TravelRequest, engine: Engine = 'g3'): Promise<GenerateResponse> {
  const { data } = await client.post<GenerateResponse>('/trip/generate', request, { params: { engine } })
  return data
}

export async function getTrip(id: number | string): Promise<TripDetail> {
  const { data } = await client.get<TripDetail>('/trip/' + id)
  return data
}

export async function reviseTrip(id: number | string, instruction: string, scope = ''): Promise<GenerateResponse> {
  const { data } = await client.post<GenerateResponse>(`/trip/${id}/revise`, { instruction, scope })
  return data
}

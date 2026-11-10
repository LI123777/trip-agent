import { client } from './client'
import type { GuideHit } from '../types'

export interface GuideSearchResult {
  ok: boolean
  hits: GuideHit[]
  cached?: boolean
}

export async function searchGuides(q: string, city?: string): Promise<GuideSearchResult> {
  const { data } = await client.get<GuideSearchResult>('/guides/search', { params: { q, city } })
  return data
}

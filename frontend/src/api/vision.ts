import { client } from './client'
import type { TravelRequest } from '../types'

export interface VisionIntakeResult {
  request: TravelRequest | null
  evidence: Record<string, string>
  meta: {
    need_clarification: boolean
    missing: string[]
    required_missing?: string[]
    low_confidence?: string[]
    prompt_version?: string
  }
  image_path?: string
}

export async function uploadVision(file: File): Promise<VisionIntakeResult> {
  const form = new FormData()
  form.append('file', file)
  const { data } = await client.post<VisionIntakeResult>('/vision/intake', form)
  return data
}

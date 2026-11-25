import { client } from './client'
import type { AgentTraceStep, GenerateResponse, TravelRequest, TripDetail, TripRevisionItem } from '../types'

export type Engine = 'g3' | 'g2' | 'g2c' | 'agent' | 'hybrid'

export interface StreamCallbacks {
  onStart?: (meta: Record<string, unknown>) => void
  onStep?: (step: AgentTraceStep) => void
  signal?: AbortSignal
}

export async function generateTrip(request: TravelRequest, engine: Engine = 'g3'): Promise<GenerateResponse> {
  const { data } = await client.post<GenerateResponse>('/trip/generate', request, { params: { engine } })
  return data
}

export async function getTrip(id: number | string): Promise<TripDetail> {
  const { data } = await client.get<TripDetail>('/trip/' + id)
  return data
}

export async function getTripRevisions(id: number | string): Promise<TripRevisionItem[]> {
  const { data } = await client.get<TripRevisionItem[]>(`/trip/${id}/revisions`)
  return data
}

export async function reviseTrip(
  id: number | string,
  instruction: string,
  scope = '',
  engine: 'hybrid' | 'agent' = 'hybrid',
): Promise<GenerateResponse> {
  const { data } = await client.post<GenerateResponse>(`/trip/${id}/revise`, { instruction, scope, engine })
  return data
}

async function consumeSse(url: string, body: unknown, callbacks: StreamCallbacks = {}): Promise<GenerateResponse> {
  const response = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
    body: JSON.stringify(body),
    signal: callbacks.signal,
  })
  if (!response.ok) {
    let message = `请求失败 (${response.status})`
    try {
      const errJson = (await response.json()) as { error?: { message?: string }; detail?: string }
      message = errJson.error?.message || errJson.detail || message
    } catch {
      // ignore non-json error body
    }
    throw new Error(message)
  }
  if (!response.body) {
    throw new Error('浏览器不支持流式响应')
  }

  const reader = response.body.getReader()
  const decoder = new TextDecoder('utf-8')
  let buffer = ''
  let finalResponse: GenerateResponse | null = null

  const processBlock = (rawBlock: string) => {
    const block = rawBlock.trim()
    if (!block || block.startsWith(':')) return
    let eventName = 'message'
    const dataLines: string[] = []
    for (const line of block.split(/\r?\n/)) {
      if (line.startsWith(':')) continue
      if (line.startsWith('event:')) eventName = line.slice(6).trim()
      else if (line.startsWith('data:')) dataLines.push(line.slice(5).trim())
    }
    if (!dataLines.length) return
    const payload = JSON.parse(dataLines.join('\n')) as Record<string, unknown>
    if (eventName === 'start') {
      callbacks.onStart?.(payload)
    } else if (eventName === 'step') {
      callbacks.onStep?.(payload as unknown as AgentTraceStep)
    } else if (eventName === 'done') {
      finalResponse = payload as unknown as GenerateResponse
    } else if (eventName === 'error') {
      throw new Error(String(payload.message || '流式规划失败'))
    }
  }

  while (true) {
    const { value, done } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    const parts = buffer.split(/\r?\n\r?\n/)
    buffer = parts.pop() ?? ''
    for (const part of parts) processBlock(part)
  }
  if (buffer.trim()) processBlock(buffer)

  if (!finalResponse) {
    throw new Error('流式连接提前结束，未收到最终行程')
  }
  return finalResponse
}

export async function generateTripStream(
  request: TravelRequest,
  engine: Engine = 'hybrid',
  callbacks: StreamCallbacks = {},
): Promise<GenerateResponse> {
  return consumeSse(`/api/trip/generate/stream?engine=${encodeURIComponent(engine)}`, request, callbacks)
}

export async function reviseTripStream(
  id: number | string,
  instruction: string,
  scope = '',
  engine: 'hybrid' | 'agent' = 'hybrid',
  callbacks: StreamCallbacks = {},
): Promise<GenerateResponse> {
  return consumeSse(`/api/trip/${id}/revise/stream`, { instruction, scope, engine }, callbacks)
}

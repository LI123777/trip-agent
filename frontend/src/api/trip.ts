import { client } from './client'
import type { AgentTraceStep, GenerateResponse, TravelRequest, TripDetail } from '../types'

export type Engine = 'g3' | 'g2' | 'g2c' | 'agent' | 'hybrid' | 'langgraph'

export interface StreamCallbacks {
  onStart?: (meta: Record<string, unknown>) => void
  onStep?: (step: AgentTraceStep) => void
  signal?: AbortSignal
}

/** 同步 POST 生成行程（适用于快速规划等非流式引擎）。 */
export async function generateTrip(request: TravelRequest, engine: Engine = 'g3'): Promise<GenerateResponse> {
  const { data } = await client.post<GenerateResponse>('/trip/generate', request, { params: { engine } })
  return data
}

export async function getTrip(id: number | string): Promise<TripDetail> {
  const { data } = await client.get<TripDetail>('/trip/' + id)
  return data
}

/** 消费后端 SSE 事件流：按双换行分块解析 start / step / done / error，实时回调每步进度并返回最终行程。 */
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

/** 流式生成行程：实时推送预检、检索与路线编排步骤，并支持通过 AbortSignal 中断。 */
export async function generateTripStream(
  request: TravelRequest,
  engine: Engine = 'hybrid',
  callbacks: StreamCallbacks = {},
): Promise<GenerateResponse> {
  return consumeSse(`/api/trip/generate/stream?engine=${encodeURIComponent(engine)}`, request, callbacks)
}

/** 流式多轮修订行程：提交局部调整范围与自然语言指令，返回新版本行程与变更 Diff。 */
export async function reviseTripStream(
  id: number | string,
  instruction: string,
  scope = '',
  engine: 'hybrid' | 'agent' | 'langgraph' = 'hybrid',
  callbacks: StreamCallbacks = {},
): Promise<GenerateResponse> {
  return consumeSse(`/api/trip/${id}/revise/stream`, { instruction, scope, engine }, callbacks)
}

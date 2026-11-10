import axios from 'axios'

export const client = axios.create({
  baseURL: '/api',
  timeout: 120000,
})

export interface ApiError {
  code: string
  message: string
}

export function toApiError(error: unknown): ApiError {
  const anyError = error as { response?: { data?: { error?: ApiError } }; message?: string }
  return anyError.response?.data?.error ?? { code: 'NETWORK', message: anyError.message ?? 'request failed' }
}

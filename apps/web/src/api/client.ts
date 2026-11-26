import type { Message, MessageResponse, SessionListItem, SessionState } from '../types'

export class ApiError extends Error {
  constructor(message: string, public status?: number, public timedOut = false) { super(message) }
}

const DEFAULT_TIMEOUT_MS = 30_000
// Keep this comfortably above the backend's default 90-second model timeout.
// Message requests can include model generation and structured validation, while
// ordinary session reads should still fail quickly when the backend is offline.
const MESSAGE_TIMEOUT_MS = 120_000

async function request<T>(path: string, init?: RequestInit, timeoutMs = DEFAULT_TIMEOUT_MS): Promise<T> {
  const controller = new AbortController()
  const timer = window.setTimeout(() => controller.abort(), timeoutMs)
  try {
    const response = await fetch(path, { ...init, signal: controller.signal })
    if (!response.ok) {
      const payload = await response.json().catch(() => ({})) as { detail?: string }
      throw new ApiError(payload.detail || `请求失败（${response.status}）`, response.status)
    }
    return await response.json() as T
  } catch (error) {
    if (error instanceof ApiError) throw error
    if (error instanceof DOMException && error.name === 'AbortError') throw new ApiError('请求等待时间过长', undefined, true)
    throw new ApiError('暂时无法连接服务，请检查后端是否已启动')
  } finally { window.clearTimeout(timer) }
}

export const api = {
  listSessions: (limit = 50, offset = 0) => request<SessionListItem[]>(`/api/sessions?limit=${limit}&offset=${offset}`),
  createSession: () => request<SessionState>('/api/sessions', { method: 'POST' }),
  getSession: (id: string) => request<SessionState>(`/api/sessions/${id}`),
  getMessages: (id: string) => request<Message[]>(`/api/sessions/${id}/messages`),
  sendMessage: (id: string, message: string, requestId: string, version: number) => request<MessageResponse>(
    `/api/sessions/${id}/messages`,
    { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ message, request_id: requestId, expected_version: version }) },
    MESSAGE_TIMEOUT_MS,
  ),
}

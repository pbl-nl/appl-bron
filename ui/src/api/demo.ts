import type { MessageWithError } from '@/components/retrieval/ChatMessage'
import { invalidateDemoSession, isDemoSessionValid } from '@/lib/demoSession'

export type DemoConfig = {
  demo_mode: true
  read_only: boolean
  capabilities: Record<string, boolean>
  limits?: Record<string, unknown>
  profile?: unknown
}
export type DemoUser = { id: string; email: string; name?: string }
export type ChatSummary = {
  id: string
  title: string
  document_ids: number[] | null
  created_at: string
  updated_at: string
  revision: number
  message_count: number
}
export type PersonalChat = ChatSummary & { messages: MessageWithError[] }
export type ChatPatch = { title?: string; document_ids?: number[] | null }

export class DemoApiError extends Error {
  constructor(message: string, public status: number) { super(message) }
}

export async function loadDemoConfig(): Promise<DemoConfig | null> {
  const response = await fetch('/demo-config', { credentials: 'same-origin', cache: 'no-store' })
  if (response.status === 404) return null
  if (!response.ok) throw new Error('De beveiligde omgeving kon niet worden geladen. Meld je opnieuw aan of probeer het later.')
  const config = await response.json()
  if (config.demo_mode !== true) throw new Error('De configuratie van de demo is niet beschikbaar.')
  return config
}

async function request<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  if (!isDemoSessionValid()) throw new DemoApiError('Je sessie is verlopen. Meld je opnieuw aan.', 401)
  const response = await fetch(`/demo${path}`, {
    method, credentials: 'same-origin', cache: 'no-store',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    ...(body === undefined ? {} : { body: JSON.stringify(body) })
  })
  if (response.status === 401 || response.status === 403) {
    invalidateDemoSession()
    throw new DemoApiError('Je sessie is verlopen of je hebt geen toegang. Meld je opnieuw aan.', response.status)
  }
  if (response.status === 204) return undefined as T
  let data: any
  try { data = await response.json() } catch {
    // Access may redirect an expired browser session to an HTML login page.
    invalidateDemoSession()
    throw new DemoApiError('De sessie kon niet worden bevestigd. Meld je opnieuw aan.', 401)
  }
  if (!response.ok) {
    const detail = typeof data.detail === 'string' ? data.detail : 'Het gesprek kon niet worden opgeslagen. Probeer opnieuw.'
    throw new DemoApiError(response.status === 409
      ? 'Dit gesprek is in een ander venster gewijzigd. Laad de opgeslagen versie voordat je verdergaat.'
      : detail, response.status)
  }
  if (!isDemoSessionValid()) throw new DemoApiError('Je sessie is verlopen.', 401)
  return data
}

export const getDemoUser = async () => (await request<{ user: DemoUser }>('/me')).user
export const listChats = async () => (await request<{ chats: ChatSummary[] }>('/chats')).chats
export const createChat = async (document_ids: number[] | null = null) =>
  (await request<{ chat: PersonalChat }>('/chats', 'POST', { document_ids })).chat
export const getChat = async (id: string) =>
  (await request<{ chat: PersonalChat }>(`/chats/${encodeURIComponent(id)}`)).chat
export const patchChat = async (id: string, revision: number, patch: ChatPatch) =>
  (await request<{ chat: PersonalChat }>(`/chats/${encodeURIComponent(id)}`, 'PATCH', { revision, ...patch })).chat
export const saveChatMessages = async (id: string, revision: number, messages: MessageWithError[]) =>
  (await request<{ chat: PersonalChat }>(`/chats/${encodeURIComponent(id)}/messages`, 'PUT', { revision, messages })).chat
export const deleteChat = (id: string) => request<void>(`/chats/${encodeURIComponent(id)}`, 'DELETE')

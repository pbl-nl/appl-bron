import type { MessageWithError } from '@/components/retrieval/ChatMessage'
import type { IngestionProgress, IngestionSchedule } from './ingestion'
export type Collection = {
  id: string
  name: string
  description: string
  kind: 'organisation' | 'personal'
  can_write: boolean
  document_count: number
  pending_count: number
  visibility: 'organisation' | 'groups'
}
export type Account = {
  id: string
  email: string
  can_create_organisation: boolean
  development: boolean
  role: 'member' | 'curator' | 'admin'
  is_admin: boolean
}
export type CollectionChat = {
  id: string
  collection_id: string
  title: string
  messages: MessageWithError[]
  document_ids: number[] | null
  revision: number
  created_at: string
  updated_at: string
}
export type DocumentRow = {
  id: number
  title: string
  filename: string
  folder: string
  status: string
}
export type Job = IngestionSchedule & {
  id: string
  document_id: number
  status: string
  stage: string
  error: string | null
  updated_at?: string
  progress?: Partial<IngestionProgress> | null
}
export type UploadResult = { filename: string; status: string; reason?: string }
export class ApiError extends Error {
  constructor(
    message: string,
    public status: number
  ) {
    super(message)
  }
}
export async function api<T>(
  path: string,
  options: RequestInit & { timeoutMs?: number } = {}
): Promise<T> {
  const { timeoutMs = 30_000, signal, ...request } = options
  const controller = new AbortController()
  let timedOut = false
  const cancel = () => controller.abort()
  if (signal?.aborted) cancel()
  else signal?.addEventListener('abort', cancel, { once: true })
  const timer = setTimeout(() => {
    timedOut = true
    controller.abort()
  }, timeoutMs)
  try {
    const response = await fetch(path, {
      ...request,
      signal: controller.signal,
      headers:
        request.body instanceof FormData
          ? request.headers
          : { 'Content-Type': 'application/json', ...request.headers }
    })
    if (!response.ok) {
      let message = 'De aanvraag kon niet worden voltooid.'
      try {
        const body = await response.json()
        if (typeof body.detail === 'string') message = body.detail
      } catch {
        /* Generic message */
      }
      throw new ApiError(message, response.status)
    }
    if (response.status === 204) return undefined as T
    if (response.headers.get('content-type')?.includes('text/html'))
      throw new Error('Je sessie is verlopen. Meld je opnieuw aan.')
    return await response.json()
  } catch (error) {
    if (timedOut)
      throw new Error('Geen reactie van BRON ontvangen. Controleer de verbinding en de documentstatus voordat je opnieuw probeert.')
    if (signal?.aborted) throw new Error('De aanvraag is afgebroken.')
    if (error instanceof TypeError)
      throw new Error('BRON is niet bereikbaar. Controleer of de app nog draait en probeer opnieuw.')
    throw error
  } finally {
    clearTimeout(timer)
    signal?.removeEventListener('abort', cancel)
  }
}
export const collectionPath = (id: string, path: string) =>
  `/api/collections/${encodeURIComponent(id)}${path}`

import type { MessageWithError } from '@/components/retrieval/ChatMessage'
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
export type Job = {
  id: string
  document_id: number
  status: string
  stage: string
  error: string | null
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
export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const response = await fetch(path, {
    ...options,
    headers:
      options.body instanceof FormData
        ? options.headers
        : { 'Content-Type': 'application/json', ...options.headers }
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
  return response.json()
}
export const collectionPath = (id: string, path: string) =>
  `/api/collections/${encodeURIComponent(id)}${path}`

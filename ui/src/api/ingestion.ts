import type { Collection } from './collections'

export type IngestionCollection = Collection & {
  queued_count: number
  running_count: number
  failed_count: number
  total_count: number
}

export type IngestionJob = {
  id: string
  collection_id: string
  document_id: number
  title: string
  filename: string
  folder: string
  status: 'pending' | 'processing' | 'complete' | 'failed'
  stage: string
  error: string | null
  updated_at: string
  mine: boolean
}

export type IngestionStatus = {
  collections: IngestionCollection[]
  jobs: IngestionJob[]
  truncated: boolean
}

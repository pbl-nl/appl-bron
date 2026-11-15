import type { Collection } from './collections'

export type IngestionMode = 'quick' | 'batch'
export type IngestionSchedule = {
  mode?: IngestionMode
  wait_reason?: string | null
  next_run_at?: string | null
}
export type IngestionCapabilities = {
  batch: { available: boolean; reason?: string | null; reason_code?: string | null }
}

export type IngestionPhase = 'reading' | 'extracting' | 'entities' | 'relations' | 'embedding' | 'saving' | 'complete' | 'failed'
export type IngestionUnit = 'fragments' | 'entities' | 'relations' | 'vectors'

export type IngestionProgressEvent = {
  phase: IngestionPhase
  at: string
  current: number | null
  total: number | null
  unit: IngestionUnit | null
}

export type IngestionProgress = {
  version: 1
  phase: IngestionPhase
  current: number | null
  total: number | null
  unit: IngestionUnit | null
  started_at: string
  last_activity_at: string | null
  finished_at: string | null
  events: IngestionProgressEvent[]
}

export type IngestionCollection = Collection & {
  queued_count: number
  running_count: number
  waiting_count?: number
  failed_count: number
  total_count: number
}

export type IngestionJob = IngestionSchedule & {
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
  progress?: Partial<IngestionProgress> | null
}

export type IngestionStatus = {
  collections: IngestionCollection[]
  jobs: IngestionJob[]
  truncated: boolean
}

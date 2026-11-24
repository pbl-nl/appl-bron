import { collectionText as tr } from '@/lib/interfaceLanguage'
import type { Collection } from '@/api/collections'
import type { IngestionCollection, IngestionSchedule, IngestionStatus } from '@/api/ingestion'

export type IngestionWatch = Record<string, { ready: number; failed: number; started?: boolean }>

// Remember the ready-document count when this user's work was queued. A failed
// import into an existing collection must not announce old documents as new.
export function advanceIngestionWatch(previous: IngestionWatch, status: IngestionStatus) {
  const watching = { ...previous }
  const available = new Map(status.collections.map((collection) => [collection.id, collection]))
  for (const job of status.jobs) {
    if (job.mine && ['pending', 'processing'].includes(job.status) && watching[job.collection_id] === undefined) {
      const collection = available.get(job.collection_id)
      if (collection) watching[job.collection_id] = { ready: collection.document_count, failed: collection.failed_count, started: true }
    }
  }
  const ready: IngestionCollection[] = []
  for (const [id, baseline] of Object.entries(watching)) {
    const collection = available.get(id)
    if (!collection) delete watching[id]
    else if (collection.pending_count > 0) watching[id] = { ...baseline, started: true }
    else if (collection.pending_count === 0) {
      if (collection.document_count > baseline.ready) {
        ready.push(collection)
        delete watching[id]
      } else if (baseline.started || collection.failed_count > baseline.failed) delete watching[id]
    }
  }
  return { watching, ready }
}

export function collectionAfterIngestion(selectedId: string, ready: Collection[], collections: Collection[]) {
  const selected = collections.find((collection) => collection.id === selectedId)
  // Respect a ready collection the user has deliberately chosen. An empty or
  // still-processing selection can follow their newly available import.
  if (selected?.document_count) return selected.id
  return ready.at(-1)?.id || selected?.id || ''
}

export function ingestionTotals(collections: IngestionCollection[]) {
  return collections.reduce((total, collection) => ({
    queued: total.queued + collection.queued_count,
    running: total.running + collection.running_count,
    waiting: total.waiting + (collection.waiting_count || 0),
    cancelled: total.cancelled + (collection.cancelled_count || 0),
    failed: total.failed + collection.failed_count,
    ready: total.ready + collection.document_count,
    total: total.total + collection.total_count
  }), { queued: 0, running: 0, waiting: 0, cancelled: 0, failed: 0, ready: 0, total: 0 })
}

export function isWaiting(job: IngestionSchedule & { status: string }) {
  return ['pending', 'processing'].includes(job.status) && !!job.wait_reason
}

export function ingestionLabel(status: string, waitReason?: string | null) {
  return status === 'cancelled' ? tr('Gestopt') : status === 'cancelling' ? tr('Bezig met stoppen') : status === 'processed' || status === 'complete' ? tr("Beschikbaar")
    : status === 'failed' ? tr("Actie nodig")
      : waitReason ? tr("Wachten") : status === 'processing' ? tr("Bezig") : tr("Wachtrij")
}

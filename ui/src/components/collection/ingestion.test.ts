import { expect, test } from 'bun:test'
import type { IngestionCollection, IngestionJob, IngestionStatus } from '@/api/ingestion'
import { advanceIngestionWatch, collectionAfterIngestion, ingestionTotals } from './ingestion'

const collection = (id: string, fields: Partial<IngestionCollection> = {}): IngestionCollection => ({
  id, name: id, description: '', kind: 'personal', can_write: true, visibility: 'groups',
  document_count: 0, pending_count: 1, queued_count: 0, running_count: 1,
  failed_count: 0, total_count: 1, ...fields
})
const job = (id: string, mine = true): IngestionJob => ({
  id: `job-${id}`, collection_id: id, document_id: 1, title: 'Document', filename: 'test.txt',
  folder: '', status: 'processing', stage: 'Tekst lezen', error: null, updated_at: '', mine
})
const snapshot = (collections: IngestionCollection[], jobs: IngestionJob[] = []): IngestionStatus => ({ collections, jobs, truncated: false })

test('an own import becomes selectable after background processing without changing a ready selection', () => {
  const pending = advanceIngestionWatch({}, snapshot([collection('new')], [job('new')]))
  expect(pending.ready).toEqual([])
  const done = collection('new', { document_count: 1, pending_count: 0, running_count: 0 })
  const finished = advanceIngestionWatch(pending.watching, snapshot([done]))
  expect(finished.ready.map((item) => item.id)).toEqual(['new'])
  expect(collectionAfterIngestion('', finished.ready, [done])).toBe('new')
  const existing = collection('existing', { document_count: 4, pending_count: 0 })
  expect(collectionAfterIngestion('existing', finished.ready, [existing, done])).toBe('existing')
  expect(advanceIngestionWatch(finished.watching, snapshot([done])).ready).toEqual([])
})

test('partial success becomes available and keeps failures visible', () => {
  const done = collection('mixed', { document_count: 2, pending_count: 0, running_count: 0, failed_count: 1, total_count: 3 })
  expect(advanceIngestionWatch({ mixed: { ready: 0, failed: 0 } }, snapshot([done])).ready[0].failed_count).toBe(1)
  expect(ingestionTotals([done])).toEqual({ cancelled: 0, queued: 0, running: 0, waiting: 0, failed: 1, ready: 2, total: 3 })
})

test('failed-only imports, another user jobs and revoked collections do not announce success', () => {
  const old = collection('old', { document_count: 4, pending_count: 0, failed_count: 1 })
  expect(advanceIngestionWatch({ old: { ready: 4, failed: 0 } }, snapshot([old])).ready).toEqual([])
  expect(advanceIngestionWatch({}, snapshot([collection('other')], [job('other', false)])).watching).toEqual({})
  expect(advanceIngestionWatch({ removed: { ready: 0, failed: 0 } }, snapshot([]))).toEqual({ watching: {}, ready: [] })
})

test('an older response received just after enqueue cannot erase a completion watch', () => {
  const watching = { new: { ready: 0, failed: 0 } }
  const older = snapshot([collection('new', { pending_count: 0, running_count: 0, total_count: 0 })])
  expect(advanceIngestionWatch(watching, older).watching).toEqual(watching)
})

test('summary counts remain complete when job details are truncated', () => {
  const many = collection('many', { queued_count: 500, waiting_count: 90, running_count: 2, pending_count: 592, failed_count: 8, document_count: 100, total_count: 700 })
  expect(ingestionTotals([many])).toEqual({ cancelled: 0, queued: 500, running: 2, waiting: 90, failed: 8, ready: 100, total: 700 })
})

test('a saved batch waiting on the provider remains watched until publication', () => {
  const waiting = collection('batch', { running_count: 0, waiting_count: 1 })
  const paused = { ...job('batch'), status: 'pending' as const, mode: 'batch' as const, wait_reason: 'batch' }
  const first = advanceIngestionWatch({}, snapshot([waiting], [paused]))
  expect(first.ready).toEqual([])
  expect(first.watching.batch.started).toBe(true)
  expect(advanceIngestionWatch(first.watching, snapshot([waiting], [paused])).watching).toEqual(first.watching)
  const complete = collection('batch', { document_count: 1, pending_count: 0, running_count: 0 })
  expect(advanceIngestionWatch(first.watching, snapshot([complete])).ready.map(item => item.id)).toEqual(['batch'])
})

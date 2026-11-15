import { collectionText as tr } from '@/lib/interfaceLanguage'
import type { IngestionPhase, IngestionProgress, IngestionUnit } from '@/api/ingestion'

export const ingestionPhases: Record<IngestionPhase, string> = {
  reading: 'Tekst lezen',
  extracting: 'Tekstfragmenten analyseren',
  entities: 'Kennisnetwerk: entiteiten samenvoegen',
  relations: 'Kennisnetwerk: relaties samenvoegen',
  embedding: 'Zoekvectoren berekenen',
  saving: 'Zoekindex opslaan',
  complete: 'Beschikbaar voor vragen',
  failed: 'Verwerking mislukt'
}

const units: Record<IngestionUnit, string> = {
  fragments: 'tekstfragmenten', entities: 'entiteiten', relations: 'relaties', vectors: 'zoekvectoren'
}

export function phaseLabel(phase?: string) {
  return phase && Object.prototype.hasOwnProperty.call(ingestionPhases, phase) ? tr(ingestionPhases[phase as IngestionPhase]) : null
}

export function waitLabel(reason?: string | null) {
  return tr(reason === 'batch' ? 'Wachten op een verwerkingsronde'
    : reason === 'capacity' ? 'Wachten op API-capaciteit'
      : reason === 'retry' ? 'Tijdelijk onderbroken; wordt automatisch hervat'
        : 'Wachten op hervatten')
}

export function progressCounts(progress?: Partial<IngestionProgress> | null) {
  if (!progress?.unit || !Object.prototype.hasOwnProperty.call(units, progress.unit)) return null
  const total = progress.total
  if (typeof total !== 'number' || !Number.isSafeInteger(total) || total <= 0) return null
  const current = progress.current
  const known = typeof current === 'number' && Number.isSafeInteger(current) && current >= 0 && current <= total
  return { total, current: known ? current : null, text: known ? tr('{{current}} van {{total}} {{unit}}', { current, total, unit: tr(units[progress.unit]) }) : `${total} ${tr(units[progress.unit])}` }
}

export function timestamp(value?: string | null) {
  if (!value) return null
  const time = Date.parse(value)
  return Number.isFinite(time) ? time : null
}

export function duration(milliseconds: number) {
  const seconds = Math.floor(Math.max(0, milliseconds) / 1000)
  if (seconds < 60) return `${seconds} sec`
  if (seconds < 3600) return `${Math.floor(seconds / 60)} min ${seconds % 60} sec`
  return tr('{{hours}} uur {{minutes}} min', { hours: Math.floor(seconds / 3600), minutes: Math.floor(seconds % 3600 / 60) })
}

export function elapsedTime(status: string, progress: Partial<IngestionProgress>, updatedAt: string | undefined, now: number) {
  const start = timestamp(progress.started_at)
  if (start === null || status === 'pending') return null
  // Completed/failed jobs must never keep counting after their terminal update.
  const end = status === 'processing' ? now : timestamp(progress.finished_at) ?? timestamp(updatedAt)
  return end === null ? null : duration(end - start)
}

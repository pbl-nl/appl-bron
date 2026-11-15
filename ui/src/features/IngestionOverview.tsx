import { useTranslation } from 'react-i18next'
import { collectionText as tr, translateApiMessage, interfaceLocale } from '@/lib/interfaceLanguage'
import { useEffect, useState } from 'react'
import { AlertCircle, ArrowRight, Check, Clock3, LoaderCircle } from 'lucide-react'
import Button from '@/components/ui/Button'
import type { IngestionCollection, IngestionJob, IngestionStatus } from '@/api/ingestion'
import { ingestionLabel, ingestionTotals, isWaiting } from '@/components/collection/ingestion'
import IngestionProgress from '@/components/collection/IngestionProgress'

function JobRow({ job, canWrite, retrying, onRetry, now }: {
  job: IngestionJob
  canWrite: boolean
  retrying: string
  onRetry: (collection: string, job: string) => void
  now: number
}) {
  useTranslation('collections')
  const failed = job.status === 'failed'
  const waiting = isWaiting(job)
  return (
    <li className="border-t px-5 py-3">
      <div className="flex flex-wrap items-start gap-3 sm:flex-nowrap">
        {waiting ? <Clock3 aria-hidden="true" className="mt-1 size-4 shrink-0 text-amber-800" />
          : job.status === 'processing' ? <LoaderCircle aria-hidden="true" className="mt-1 size-4 shrink-0 animate-spin text-sky-700" />
          : failed ? <AlertCircle aria-hidden="true" className="mt-1 size-4 shrink-0 text-red-700" />
            : job.status === 'complete' ? <Check aria-hidden="true" className="mt-1 size-4 shrink-0 text-emerald-700" /> : null}
        <div className="min-w-0 flex-1 basis-[60%]">
          <p className="text-sm font-medium break-words">{job.title || job.filename}</p>
          <IngestionProgress job={job} title={job.title || job.filename} now={now} />
          {failed && <p role="alert" className="mt-1 text-sm text-red-800">{(job.error && translateApiMessage(job.error)) || tr("Verwerking mislukt. Controleer het bestand en probeer opnieuw.")}</p>}
          <details className="text-muted-foreground mt-1 text-xs">
            <summary className="w-fit cursor-pointer rounded focus-visible:outline-2 focus-visible:outline-sky-700">{tr("Bestandsdetails")}</summary>
            <p className="mt-1 break-words">{job.folder ? job.folder + '/' : ''}{job.filename}</p>
            {job.updated_at && <p className="mt-1">{tr("Bijgewerkt:")}{" "}{new Date(job.updated_at).toLocaleString(interfaceLocale())}</p>}
          </details>
        </div>
        <div className="ml-auto flex shrink-0 flex-col items-end gap-2">
          <span className={`rounded-full px-2.5 py-1 text-xs ${failed ? 'bg-red-50 text-red-800' : job.status === 'complete' ? 'bg-emerald-50 text-emerald-800' : waiting ? 'bg-amber-50 text-amber-900' : 'bg-sky-50 text-sky-800'}`}>{ingestionLabel(job.status, job.wait_reason)}</span>
          {job.mode === 'batch' && <span className="text-muted-foreground text-[11px]">{tr('Kan wachten')}</span>}
          {failed && canWrite && <Button size="sm" variant="outline" disabled={!!retrying} onClick={() => onRetry(job.collection_id, job.id)}>
            {retrying === job.id && <LoaderCircle aria-hidden="true" className="size-3 animate-spin" />}{tr("Opnieuw proberen")}{" "}</Button>}
        </div>
      </div>
    </li>
  )
}

export default function IngestionOverview({ status, error, transferCount, blocked, retrying, onRetry, onRefresh, onCollection, onQuery }: {
  status: IngestionStatus | null
  error: string
  transferCount: number
  blocked: boolean
  retrying: string
  onRetry: (collection: string, job: string) => void
  onRefresh: () => void
  onCollection: (id: string) => void
  onQuery: (id: string) => void
}) {
  useTranslation('collections')
  const [filter, setFilter] = useState<'all' | 'active' | 'failed' | 'ready'>('all')
  const [now, setNow] = useState(Date.now)
  const totals = ingestionTotals(status?.collections || [])
  useEffect(() => {
    if (!totals.running && !totals.waiting) return
    setNow(Date.now())
    const timer = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [totals.running, totals.waiting])
  const visible = (collection: IngestionCollection) => collection.total_count > 0 && (
    filter === 'all' || (filter === 'active' && collection.pending_count > 0)
    || (filter === 'failed' && collection.failed_count > 0) || (filter === 'ready' && collection.document_count > 0)
  )
  const collections = status?.collections.filter(visible) || []
  return (
    <div className="mx-auto w-full max-w-5xl px-5 py-8 md:px-10">
      <h1 className="text-3xl font-semibold tracking-tight">{tr("Verwerking")}</h1>
      <p className="text-muted-foreground mt-3 text-sm">{tr("Je kunt ondertussen verder werken. Laat BRON draaien om volgende stappen automatisch uit te voeren. Na opnieuw starten wordt opgeslagen werk hervat.")}</p>
      {transferCount > 0 && <p role="status" className="mt-4 flex items-center gap-2 rounded-xl bg-sky-50 p-4 text-sm text-sky-900"><LoaderCircle aria-hidden="true" className="size-4 animate-spin" />{transferCount}{" "}{tr("bestand(en) worden overgedragen. Houd dit browservenster open.")}</p>}
      {error && <div role="alert" className="mt-4 rounded-xl bg-amber-50 p-4 text-sm text-amber-950"><p>{translateApiMessage(error)}</p><button className="mt-2 underline" onClick={onRefresh}>{tr("Opnieuw laden")}</button></div>}
      {!status ? <p role="status" className="mt-8 text-sm">{tr("Verwerking laden…")}</p> : <>
        <dl className="mt-6 grid grid-cols-2 gap-3 sm:grid-cols-5" aria-label={tr("Verwerkingsstatus")}>
          {([[tr("Wachtrij"), totals.queued], [tr("Bezig"), totals.running], [tr("Wachten"), totals.waiting], [tr("Beschikbaar"), totals.ready], [tr("Actie nodig"), totals.failed]] as const).map(([label, count]) => (
            <div key={label} className={`rounded-xl border p-4 ${label === tr("Actie nodig") && count ? 'border-red-200 bg-red-50 text-red-900' : label === tr('Wachten') && count ? 'border-amber-200 bg-amber-50 text-amber-950' : 'bg-background'}`}><dt className="text-xs">{label}</dt><dd className="mt-1 text-2xl font-semibold tabular-nums">{count}</dd></div>
          ))}
        </dl>
        <div className="mt-6 flex flex-wrap items-center justify-between gap-3">
          <label className="flex items-center gap-2 text-sm">{tr("Toon")}{" "}<select aria-label={tr("Filter verwerking")} value={filter} onChange={(event) => setFilter(event.target.value as typeof filter)} className="bg-background rounded-lg border px-3 py-2">
              <option value="all">{tr("Alle collecties")}</option><option value="active">{tr("Nog in verwerking")}</option><option value="failed">{tr("Actie nodig")}</option><option value="ready">{tr("Met beschikbare bestanden")}</option>
            </select>
          </label>
          <span className="text-muted-foreground text-xs">{tr("Status wordt automatisch bijgewerkt")}</span>
        </div>
        <div className="mt-4 space-y-5">
          {collections.map((collection) => {
            const jobs = status.jobs.filter((job) => job.collection_id === collection.id)
            const current = jobs.filter((job) => job.status !== 'complete' && (filter !== 'failed' || job.status === 'failed'))
            const complete = jobs.filter((job) => job.status === 'complete')
            return <section key={collection.id} className="overflow-hidden rounded-xl border" aria-label={collection.name}>
              <div className="p-5">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0"><h2 className="font-semibold break-words">{collection.name}</h2><p className="text-muted-foreground mt-1 text-xs">{collection.document_count}{" "}{tr("van")}{" "}{collection.total_count}{" "}{tr("beschikbaar")}{collection.failed_count > 0 ? ` · ${collection.failed_count} ${tr('mislukt')}` : ''}</p></div>
                  <div className="flex flex-wrap gap-2"><Button size="sm" variant="outline" disabled={blocked} onClick={() => onCollection(collection.id)}>{tr("Collectie bekijken")}</Button><Button size="sm" disabled={blocked || !collection.document_count} onClick={() => onQuery(collection.id)}>{tr("Stel een vraag")}<ArrowRight aria-hidden="true" className="size-3" /></Button></div>
                </div>
                <progress aria-label={tr('{{name}}: beschikbare bestanden', { name: collection.name })} value={collection.document_count} max={Math.max(1, collection.total_count)} className="mt-4 h-2 w-full accent-sky-700" />
                {collection.pending_count > 0 && <p className="mt-2 text-xs text-sky-800">{tr('{{queued}} in wachtrij · {{running}} bezig · {{waiting}} wachten', { queued: collection.queued_count, running: collection.running_count, waiting: collection.waiting_count || 0 })}</p>}
              </div>
              {current.length > 0 && <ul>{current.map((job) => <JobRow key={job.id} job={job} canWrite={collection.can_write} retrying={retrying} onRetry={onRetry} now={now} />)}</ul>}
              {complete.length > 0 && <details className="border-t"><summary className="cursor-pointer px-5 py-3 text-sm focus-visible:outline-2 focus-visible:outline-sky-700">{tr("Beschikbare bestanden (")}{complete.length})</summary><ul>{complete.map((job) => <JobRow key={job.id} job={job} canWrite={collection.can_write} retrying={retrying} onRetry={onRetry} now={now} />)}</ul></details>}
            </section>
          })}
          {!collections.length && <p className="text-muted-foreground rounded-xl border border-dashed p-8 text-center text-sm">{totals.total ? tr("Geen collecties met deze status.") : tr("Nog geen bestanden toegevoegd. Voeg bestanden toe via Collecties.")}</p>}
        </div>
        {status.truncated && <p className="text-muted-foreground mt-4 text-xs">{tr("De aantallen omvatten alle bestanden. Hier staan de laatste 500 taken; open een collectie voor meer bestandsdetails.")}</p>}
      </>}
    </div>
  )
}

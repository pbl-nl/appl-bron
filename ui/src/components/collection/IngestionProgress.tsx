import { useTranslation } from 'react-i18next'
import { collectionText as tr, translateApiMessage, interfaceLocale } from '@/lib/interfaceLanguage'
import type { IngestionProgress as Progress, IngestionProgressEvent, IngestionSchedule } from '@/api/ingestion'
import { duration, elapsedTime, phaseLabel, progressCounts, timestamp, waitLabel } from './ingestionProgressModel'
import { isWaiting } from './ingestion'

type ProgressJob = IngestionSchedule & {
  status: string
  stage: string
  updated_at?: string
  progress?: Partial<Progress> | null
}

function eventText(event: IngestionProgressEvent) {
  const label = phaseLabel(event.phase)
  const counts = progressCounts(event)
  return label ? `${label}${counts ? ` · ${counts.text}` : ''}` : null
}

export default function IngestionProgress({ job, title, now = Date.now(), details = true }: {
  job: ProgressJob
  title: string
  now?: number
  details?: boolean
}) {
  useTranslation('collections')
  const active = job.status === 'processing'
  const queued = job.status === 'pending'
  const waiting = isWaiting(job)
  const progress = (!queued || waiting) && job.progress?.version === 1 ? job.progress : null
  const label = progress ? phaseLabel(progress.phase) : null
  const counts = (active || waiting) && progress ? progressCounts(progress) : null
  const elapsed = progress ? elapsedTime(waiting ? 'processing' : job.status, progress, job.updated_at, now) : null
  const activity = progress ? timestamp(progress.last_activity_at) : null
  const nextRun = waiting ? timestamp(job.next_run_at) : null
  const events = progress?.events?.slice(-12).filter((event) => eventText(event) && timestamp(event.at) !== null) || []
  return <div className="mt-1 min-w-0 text-xs">
    {job.status === 'cancelling' && <p className="text-amber-900 dark:text-amber-300">{tr(job.desired_mode ? 'Lopende aanvragen afhandelen; daarna automatisch verder.' : 'Lopende aanvragen afhandelen. Nieuwe aanvragen zijn gestopt.')}</p>}
    {job.status === 'cancelled' && <p className="text-muted-foreground">{tr('Gestopt. Het bestand en voltooide stappen zijn bewaard.')}</p>}
    {job.control_error && <p role="alert" className="mt-2 text-amber-900 dark:text-amber-300">{tr('De providerafhandeling is nog niet gelukt. BRON probeert opnieuw; controleer de API-toegang als dit aanhoudt.')}</p>}
    {!!job.batch_rounds && <p className="mt-1 text-muted-foreground">{tr('Batch: {{done}} van {{total}} batches afgehandeld', { done: job.batch_completed || 0, total: job.batch_rounds })}</p>}
    {job.batch_wait_since && <p className="mt-1 text-muted-foreground">{tr('Wachten sinds:')} {new Date(job.batch_wait_since).toLocaleString(interfaceLocale())}</p>}
    {job.quick_after && ['pending','processing'].includes(job.status) && <p className="mt-1 text-muted-foreground">{tr('Overstap naar Snel vanaf:')} {new Date(job.quick_after).toLocaleString(interfaceLocale())}</p>}
    {(active || queued) && <p className={waiting ? 'font-medium text-amber-900 dark:text-amber-300' : active ? 'text-sky-800 dark:text-sky-300' : 'text-muted-foreground'}>{waiting ? waitLabel(job.wait_reason) : label || translateApiMessage(job.stage) || tr("In wachtrij")}</p>}
    {waiting && label && <p className="text-muted-foreground mt-1">{label}</p>}
    {nextRun !== null && <p className="text-muted-foreground mt-1">
      {tr(job.wait_reason === 'batch' ? 'Volgende statuscontrole:' : 'Opnieuw proberen vanaf:')}{' '}
      <time dateTime={job.next_run_at!}>{new Date(nextRun).toLocaleString(interfaceLocale())}</time>
      {job.wait_reason === 'batch' && <span className="block">{tr('Dit is een controlemoment, geen eindtijd.')}</span>}
    </p>}
    {waiting && <p className="text-muted-foreground mt-1">{tr('Voltooide stappen blijven bewaard.')}</p>}
    {counts && <div className="mt-2 max-w-lg">
      <p className="text-muted-foreground tabular-nums">{counts.text}</p>
      {counts.current !== null && <progress
        aria-label={`${title}: ${progress?.unit === 'fragments' ? tr("tekstfragmenten geanalyseerd") : tr("voortgang van deze fase")}`}
        aria-valuetext={counts.text}
        value={counts.current} max={counts.total}
        className="mt-1 h-1.5 w-full overflow-hidden rounded-full accent-sky-700"
      />}
    </div>}
    {(elapsed || ((active || waiting) && activity !== null)) && <p className="text-muted-foreground mt-2 flex flex-wrap gap-x-3 gap-y-1 tabular-nums">
      {elapsed && <span>{job.status === 'complete' ? tr("Verwerkt in") : active || waiting ? tr("Verstreken") : tr("Verwerkingsduur")} {elapsed}</span>}
      {(active || waiting) && activity !== null && <span title={new Date(activity).toLocaleString(interfaceLocale())}>{tr("Laatste activiteit")}{" "}{now - activity < 5000 ? tr("zojuist") : tr('{{duration}} geleden', { duration: duration(now - activity) })}</span>}
    </p>}
    {details && progress && <details className="text-muted-foreground mt-2">
      <summary className="w-fit cursor-pointer rounded focus-visible:outline-2 focus-visible:outline-sky-700">{tr("Verwerkingsdetails")}</summary>
      <div className="mt-2 border-l-2 border-sky-100 pl-3 dark:border-sky-900">
        <p>{tr('Verwerking:')}{' '}{tr(job.mode === 'batch' ? 'Kan wachten' : job.mode === 'hybrid' ? 'Hybride' : 'Snel')}</p>
        {job.created_at && <p>{tr('Toegevoegd:')} {new Date(job.created_at).toLocaleString(interfaceLocale())}</p>}
        {timestamp(progress.started_at) !== null && <p>{tr("Gestart:")}{" "}{new Date(progress.started_at!).toLocaleString(interfaceLocale())}</p>}
        {events.length > 0 && <ol aria-label={tr('Verwerkingsstappen van {{title}}', { title })} className="mt-2 space-y-1.5">
          {events.map((event, index) => <li key={`${event.at}-${index}`} className="flex flex-wrap gap-x-2">
            <time dateTime={event.at} className="tabular-nums">{new Date(event.at).toLocaleTimeString(interfaceLocale())}</time>
            <span>{eventText(event)}</span>
          </li>)}
        </ol>}
        {active && <p className="mt-2 leading-relaxed">{tr("De teller geldt voor de huidige fase. Het samenvoegen van het kennisnetwerk kan langer duren.")}</p>}
      </div>
    </details>}
  </div>
}

import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { LoaderCircle, MoreHorizontal } from 'lucide-react'
import { api, collectionPath } from '@/api/collections'
import Button from '@/components/ui/Button'
import Modal from './Modal'
import { collectionText as tr, translateApiMessage } from '@/lib/interfaceLanguage'

export type ActionJob = { id: string; status: string; mode?: string; title?: string; filename?: string }
type Action = 'cancel' | 'quick' | 'resume' | 'retry' | 'delete'
const labels: Record<Action, string> = { cancel: 'Verwerking stoppen', quick: 'Verder met Snel', resume: 'Verwerking hervatten', retry: 'Opnieuw proberen', delete: 'Bestand verwijderen' }
const descriptions: Record<Action, string> = {
  cancel: 'Het bestand en voltooide stappen blijven bewaard. Nieuwe aanvragen stoppen direct. Lopende aanvragen worden afgehandeld; al uitgevoerd werk kan in rekening worden gebracht.',
  quick: 'Voltooide resultaten worden hergebruikt. We wachten eerst tot lopende batches zijn afgehandeld. Daarna gaan ontbrekende stappen verder tegen het standaard API-tarief.',
  resume: 'Ga verder in de gekozen verwerkingswijze, met behoud van voltooide stappen. Bij onzekere eerdere aanvragen vraagt BRON eerst om opnieuw proberen.',
  retry: 'Controleer eerst de foutmelding en je API-instellingen. Voltooide, bruikbare stappen blijven bewaard. Bij gewijzigde instellingen of een onbekende eerdere uitkomst kan opnieuw proberen extra API-kosten geven.',
  delete: 'Het bestand en de zoekindex worden verwijderd uit deze collectie. Dit kan niet ongedaan worden gemaakt. Lopende verwerking stopt en externe bestanden worden opgeruimd. Eerdere API-kosten blijven bestaan.'
}
export function processingActions(jobs: ActionJob[]): Action[] {
  if (!jobs.length) return []
  return [
    ...(jobs.every(j => ['pending', 'processing', 'cancelling', 'failed'].includes(j.status)) ? ['cancel' as const] : []),
    ...(jobs.every(j => j.status !== 'complete' && j.mode !== 'quick') ? ['quick' as const] : []),
    ...(jobs.every(j => j.status === 'cancelled') ? ['resume' as const] : []),
    ...(jobs.length === 1 && jobs[0].status === 'failed' ? ['retry' as const] : []),
    'delete'
  ] as Action[]
}

export default function ProcessingActions({ collectionId, jobs, onDone, disabled = false, bulk = false }: {
  collectionId: string; jobs: ActionJob[]; onDone: () => void | Promise<unknown>; disabled?: boolean; bulk?: boolean
}) {
  useTranslation('collections')
  const [choice, setChoice] = useState<{ action: Action; jobs: ActionJob[] } | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const actions = processingActions(jobs)
  async function execute() {
    if (!choice) return
    setBusy(true); setError('')
    try {
      const path = choice.action === 'retry' ? `/jobs/${choice.jobs[0].id}/retry` : '/processing-control'
      await api(collectionPath(collectionId, path), { method: 'POST', body: JSON.stringify({ action: choice.action, jobs: choice.jobs.map(j => j.id) }) })
      setChoice(null)
      setNotice(choice.action === 'delete' ? 'Bestand verwijderd. Opruimen gaat op de achtergrond verder.' : 'Actie ontvangen. De status wordt automatisch bijgewerkt.')
      await onDone()
    } catch (e) { setError(e instanceof Error ? e.message : 'De actie is niet gelukt.') }
    finally { setBusy(false) }
  }
  return <div className="text-xs">
    <details className="relative" key={choice ? 'confirming' : notice}>
      <summary className={`flex min-h-8 cursor-pointer list-none items-center justify-end gap-1 rounded-md px-2 py-1 hover:bg-muted focus-visible:outline-2 focus-visible:outline-sky-700 ${disabled ? 'pointer-events-none opacity-50' : ''}`} aria-label={bulk ? tr('Acties voor selectie') : tr('Acties voor {{title}}', { title: jobs[0]?.title || jobs[0]?.filename || '' })}>
        <MoreHorizontal aria-hidden="true" className="size-4" />{tr(bulk ? 'Acties voor selectie' : 'Acties')}
      </summary>
      <div className="mt-1 flex flex-col gap-1 rounded-lg border bg-background p-1.5 shadow-sm">
        {bulk && <p className="px-3 py-1 text-muted-foreground">{tr('Alleen acties die voor de hele selectie beschikbaar zijn, worden getoond.')}</p>}
        {actions.map(action => <button key={action} disabled={disabled || busy || jobs.length > 100} onClick={() => { setChoice({ action, jobs: [...jobs] }); setError(''); setNotice('') }} className={`rounded px-3 py-2 text-left hover:bg-muted focus-visible:outline-2 disabled:opacity-50 ${action === 'delete' ? 'text-red-700 dark:text-red-300' : ''}`}>{tr(labels[action])}</button>)}
      </div>
    </details>
    {notice && <p role="status" className="mt-2 max-w-xs text-muted-foreground">{tr(notice)}</p>}
    {choice && <Modal title={tr(labels[choice.action])} onClose={() => { if (!busy) setChoice(null) }}>
      <p className="text-sm leading-6">{tr(descriptions[choice.action])}</p>
      <ul className="my-4 max-h-40 overflow-auto rounded-lg bg-muted p-3 text-sm">{choice.jobs.map(job => <li className="break-words py-1" key={job.id}>{job.title || job.filename}</li>)}</ul>
      {choice.action !== 'delete' && <p className="mb-4 text-xs text-muted-foreground">{tr('Laat BRON draaien. Het afhandelen bij de provider kan enkele minuten duren.')}</p>}
      {error && <p role="alert" className="mb-4 text-sm text-red-700">{translateApiMessage(error)}</p>}
      <div className="flex justify-end gap-2"><Button variant="outline" disabled={busy} onClick={() => setChoice(null)}>{tr('Terug')}</Button><Button disabled={busy} variant={choice.action === 'delete' ? 'destructive' : 'default'} onClick={() => void execute()}>{busy && <LoaderCircle className="size-4 animate-spin" />}{tr(choice.action === 'delete' ? 'Definitief verwijderen' : 'Bevestigen')}</Button></div>
    </Modal>}
  </div>
}

import { useId } from 'react'
import { useTranslation } from 'react-i18next'
import { Clock3, Zap } from 'lucide-react'
import type { IngestionCapabilities, IngestionMode } from '@/api/ingestion'
import { collectionText as tr, translateApiMessage } from '@/lib/interfaceLanguage'

const unavailableReasons: Record<string, string> = {
  unsupported_provider: 'Kan wachten is beschikbaar voor de rechtstreeks aangesloten OpenAI-API.',
  unsupported_model: 'Kan wachten is nog niet beschikbaar voor deze combinatie van modellen. Kies Snel.',
  missing_credentials: 'Stel eerst de verbinding voor het taalmodel en embeddings in bij Instellingen.',
  disabled: 'Batchverwerking is uitgeschakeld door de beheerder. Bestaande batches worden wel hervat.',
  unavailable: 'De beschikbaarheid kon niet worden gecontroleerd. Open de collectie opnieuw of kies Snel.'
}

function batchUnavailableReason(capabilities: IngestionCapabilities | null) {
  if (!capabilities) return tr('Beschikbaarheid controleren…')
  if (capabilities.batch.available) return null
  return translateApiMessage(unavailableReasons[capabilities.batch.reason_code || ''] || capabilities.batch.reason || 'Kan wachten is op deze installatie niet beschikbaar.')
}

export default function UploadModeSelector({ mode, onChange, capabilities, disabled = false, switchAfterHours = '', onSwitchAfterHours }: {
  mode: IngestionMode
  onChange: (mode: IngestionMode) => void
  capabilities: IngestionCapabilities | null
  disabled?: boolean
  switchAfterHours?: string
  onSwitchAfterHours?: (value: string) => void
}) {
  useTranslation('collections')
  const id = useId()
  const unavailable = batchUnavailableReason(capabilities)
  return <fieldset disabled={disabled} aria-describedby={`${id}-explanation`} className="mt-4">
    <legend className="mb-2 text-xs font-medium">{tr('Wanneer heb je de bestanden nodig?')}</legend>
    <div className="grid max-w-xl grid-cols-1 sm:grid-cols-3 gap-2">
      {([
        { value: 'quick', label: 'Snel', Icon: Zap },
        { value: 'hybrid', label: 'Hybride', Icon: Zap },
        { value: 'batch', label: 'Kan wachten', Icon: Clock3 }
      ] as const).map(({ value, label, Icon }) => <label key={value} className={`relative flex min-h-11 items-center gap-2 rounded-lg border px-3 py-2 text-sm transition ${mode === value ? 'border-sky-700 bg-sky-50 text-sky-900 dark:bg-sky-950 dark:text-sky-100' : 'bg-background'} ${disabled || (value !== 'quick' && unavailable) ? 'cursor-not-allowed opacity-60' : 'cursor-pointer hover:border-sky-500'}`}>
        <input type="radio" name={`${id}-mode`} value={value} checked={mode === value}
          disabled={value !== 'quick' && !!unavailable} onChange={() => onChange(value)}
          aria-describedby={value !== 'quick' && unavailable ? `${id}-unavailable` : `${id}-explanation`}
          className="size-3.5 accent-sky-700 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-sky-700" />
        <Icon aria-hidden="true" className="size-4 shrink-0" /><span>{tr(label)}</span>
      </label>)}
    </div>
    <p id={`${id}-explanation`} aria-live="polite" className="text-muted-foreground mt-2 max-w-xl text-xs leading-5">
      {tr(mode === 'quick'
        ? 'Verwerken zodra er capaciteit is. Standaard API-tarief.'
        : mode === 'hybrid' ? 'Eerste analyse via Batch; vervolgstappen via Snel. Minder wachtrondes, met een combinatie van batch- en standaardtarief.'
        : 'Lager API-tarief. Elke verwerkingsronde heeft een venster van 24 uur; een rapport kan meerdere rondes nodig hebben en langer dan een dag duren.')}
      {' '}{tr('Het uploaden begint direct.')}
    </p>
    {mode !== 'quick' && onSwitchAfterHours && <div className="mt-3 max-w-xl">
      <label htmlFor={`${id}-deadline`} className="block text-xs font-medium">{tr('Automatisch verder met Snel')}</label>
      <select id={`${id}-deadline`} value={switchAfterHours} onChange={event => onSwitchAfterHours(event.target.value)} className="mt-1 rounded-lg border bg-background px-3 py-2 text-sm">
        <option value="">{tr('Uit — ik kies zelf')}</option>
        {[1,6,24,48].map(hours => <option key={hours} value={hours}>{hours === 1 ? tr('Na 1 uur') : tr('Na {{count}} uur', {count:hours})}</option>)}
      </select>
      <p className="mt-1 text-xs leading-5 text-muted-foreground">{tr('Vanaf dit moment na upload start BRON de overstap. Lopende batches worden eerst afgehandeld; daarna geldt het standaard API-tarief. Dit is geen gegarandeerde eindtijd.')}</p>
    </div>}
    {unavailable && <p id={`${id}-unavailable`} className="text-muted-foreground mt-1 text-xs leading-5">{unavailable}</p>}
  </fieldset>
}

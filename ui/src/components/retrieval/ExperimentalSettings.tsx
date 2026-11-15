import type { ReactNode } from 'react'
import type { QueryRequest } from '@/api/lightrag'
import { useSettingsStore } from '@/stores/settings'
import { experimentalSettingsOff } from '@/lib/experimentalSettings'

function Option({ id, label, checked, disabled = false, onChange, children }: {
  id: string
  label: string
  checked: boolean
  disabled?: boolean
  onChange: (checked: boolean) => void
  children: ReactNode
}) {
  return <div>
    <label htmlFor={id} className="flex cursor-pointer items-start gap-2 font-medium">
      <input id={id} type="checkbox" checked={checked} disabled={disabled}
        onChange={event => onChange(event.target.checked)} className="mt-0.5 size-4 shrink-0 accent-primary" />
      <span>{label}</span>
    </label>
    <details className="ml-6 mt-1 text-muted-foreground leading-relaxed">
      <summary className="w-fit cursor-pointer rounded focus-visible:outline-2">Toelichting</summary>
      <p className="mt-1">{children}</p>
    </details>
  </div>
}

export default function ExperimentalSettings() {
  const settings = useSettingsStore(state => state.querySettings)
  const update = (value: Partial<QueryRequest>) => useSettingsStore.getState().updateQuerySettings(value)
  const context = settings.context_strategy || 'none'
  const active = [context !== 'none', settings.intent_policy === 'clarify',
    settings.table_passage_policy === 'compact', settings.method_reservation_policy === 'selected-documents-v1',
    settings.temporal_policy === 'research', settings.metadata_route === 'verified-v1'].filter(Boolean).length
  return <details className="rounded border p-3" data-testid="experimental-settings">
    <summary className="cursor-pointer font-semibold leading-relaxed">
      Experimentele verbeteringen
      <span className="ml-2 rounded bg-muted px-1.5 py-0.5 text-[10px] font-normal">{active ? `${active} actief` : 'Uit'}</span>
    </summary>
    <div className="mt-3 flex flex-col gap-4">
      <p className="text-muted-foreground leading-relaxed">Resultaat en tokengebruik verschillen per vraag. Je keuzes blijven bewaard.</p>
      <Option id="experiment-metadata-route" label="Vragen over auteurs gericht zoeken"
        checked={settings.metadata_route === 'verified-v1'}
        onChange={checked => update({ metadata_route: checked ? 'verified-v1' : 'off' })}>
        Proef: gebruikt gecontroleerde auteurs- en rapportgegevens wanneer die beschikbaar zijn, met een klein bronbudget. Andere vragen blijven de gewone zoekaanpak gebruiken.
      </Option>
      <Option id="experiment-intent" label="Onduidelijke vragen verduidelijken"
        checked={settings.intent_policy === 'clarify'} disabled={settings.retrieval_strategy === 'fused'}
        onChange={checked => update({ intent_policy: checked ? 'clarify' : 'current' })}>
        Bij onduidelijke verwijzingen: vraagt door of behoudt beide betekenissen. Kan onnodig zoeken besparen.
        {settings.retrieval_strategy === 'fused' && ' Kies hiervoor een zoekaanpak met bewijsselectie of deelvragen.'}
      </Option>
      <Option id="experiment-tables" label="Kleine tabellen bijeenhouden"
        checked={settings.table_passage_policy === 'compact'}
        onChange={checked => update({ table_passage_policy: checked ? 'compact' : 'current' })}>
        Bij tabelvragen: houdt herkenbare kleine tabellen en koppen samen in één bronverwijzing.
      </Option>
      <Option id="experiment-methods" label="Methodecontext beperken"
        checked={settings.method_reservation_policy === 'selected-documents-v1'}
        onChange={checked => update({ method_reservation_policy: checked ? 'selected-documents-v1' : 'current' })}>
        Bij brede vragen: voegt minder methodepassages toe. Kan tokens besparen, maar nuances missen.
      </Option>
      <div>
        <label htmlFor="source-context" className="font-medium">Broncontext en ontbrekend bewijs</label>
        <select id="source-context" className="mt-2 w-full rounded border bg-background p-2" value={context}
          onChange={event => update({ context_strategy: event.target.value as QueryRequest['context_strategy'] })}>
          <option value="none">Uit — huidige zoekaanpak</option>
          <option value="metadata">Koppen en datums meenemen</option>
          <option value="structured">Ook bronverwijzingen volgen</option>
          <option value="adaptive">Ook ontbrekend bewijs zoeken</option>
        </select>
        <ul className="ml-3 mt-1 list-disc pl-3 text-muted-foreground leading-relaxed"><li>
          {context === 'adaptive' ? 'Bij ontbrekend bewijs: volgt verwijzingen en zoekt maximaal één extra ronde. Kan meer tokens kosten.'
            : context === 'structured' ? 'Bij bronverwijzingen: haalt gekoppelde passages erbij, met koppen en datums. Kan meer tokens kosten.'
            : 'Bij losse passages: geeft koppen en datums mee. Kan meer tokens kosten.'}
        </li></ul>
      </div>
      <Option id="experiment-time" label="Meetjaar en publicatiedatum onderscheiden"
        checked={settings.temporal_policy === 'research'}
        onChange={checked => update({ temporal_policy: checked ? 'research' : 'current',
          ...(checked && context === 'none' ? { context_strategy: 'metadata' } : {}) })}>
        Bij historische vragen: scheidt meetjaar, publicatie en latere correcties. Zet broncontext aan.
      </Option>
      {context !== 'none' && <div>
        <label htmlFor="knowledge-cutoff" className="font-medium">Alleen bronnen gepubliceerd uiterlijk op</label>
        <input id="knowledge-cutoff" type="date" className="mt-2 w-full rounded border bg-background p-2"
          value={settings.temporal_cutoff || ''} onChange={event => update({ temporal_cutoff: event.target.value || null })} />
        <ul className="ml-3 mt-1 list-disc pl-3 text-muted-foreground leading-relaxed"><li>
          Voor wat toen bekend was. Leeg = alle datums; onbekende publicatiedatums vallen buiten een ingestelde grens.
        </li></ul>
      </div>}
      <button type="button" className="self-start rounded border px-2 py-1.5 hover:bg-muted disabled:opacity-50"
        disabled={!active} onClick={() => update(experimentalSettingsOff)}>Deze opties uitzetten</button>
    </div>
  </details>
}

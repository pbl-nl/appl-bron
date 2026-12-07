import type { ReactNode } from 'react'
import type { QueryRequest } from '@/api/lightrag'
import { useSettingsStore } from '@/stores/settings'
import { experimentalSettingsOff } from '@/lib/experimentalSettings'
import { useTranslation } from 'react-i18next'

function Option({ id, label, checked, disabled = false, onChange, children }: {
  id: string
  label: string
  checked: boolean
  disabled?: boolean
  onChange: (checked: boolean) => void
  children: ReactNode
}) {
  const { t } = useTranslation('settingsHelp')
  return <div>
    <label htmlFor={id} className="flex cursor-pointer items-start gap-2 font-medium">
      <input id={id} type="checkbox" checked={checked} disabled={disabled}
        onChange={event => onChange(event.target.checked)} className="mt-0.5 size-4 shrink-0 accent-primary" />
      <span>{label}</span>
    </label>
    <details className="ml-6 mt-1 text-muted-foreground leading-relaxed">
      <summary className="w-fit cursor-pointer rounded focus-visible:outline-2">{t('experiments.explanation')}</summary>
      <p className="mt-1">{children}</p>
    </details>
  </div>
}

export default function ExperimentalSettings() {
  const { t } = useTranslation('settingsHelp')
  const settings = useSettingsStore(state => state.querySettings)
  const update = (value: Partial<QueryRequest>) => useSettingsStore.getState().updateQuerySettings(value)
  const context = settings.context_strategy || 'none'
  const active = [context !== 'none', settings.intent_policy === 'clarify',
    settings.table_passage_policy === 'compact', settings.method_reservation_policy === 'selected-documents-v1',
    settings.temporal_policy === 'research', settings.metadata_route === 'verified-v1'].filter(Boolean).length
  return <details className="rounded border p-3" data-testid="experimental-settings">
    <summary className="cursor-pointer font-semibold leading-relaxed">
      {t('experiments.title')}
      <span className="ml-2 rounded bg-muted px-1.5 py-0.5 text-[10px] font-normal">{active ? t('experiments.active', { count: active }) : t('experiments.off')}</span>
    </summary>
    <div className="mt-3 flex flex-col gap-4">
      <p className="text-muted-foreground leading-relaxed">{t('experiments.intro')}</p>
      <Option id="experiment-metadata-route" label={t('experiments.metadata')}
        checked={settings.metadata_route === 'verified-v1'}
        onChange={checked => update({ metadata_route: checked ? 'verified-v1' : 'off' })}>
        {t('experiments.metadataHelp')}
      </Option>
      <Option id="experiment-intent" label={t('experiments.intent')}
        checked={settings.intent_policy === 'clarify'} disabled={settings.retrieval_strategy === 'fused'}
        onChange={checked => update({ intent_policy: checked ? 'clarify' : 'current' })}>
        {t('experiments.intentHelp')}
        {settings.retrieval_strategy === 'fused' && t('experiments.intentUnavailable')}
      </Option>
      <Option id="experiment-tables" label={t('experiments.tables')}
        checked={settings.table_passage_policy === 'compact'}
        onChange={checked => update({ table_passage_policy: checked ? 'compact' : 'current' })}>
        {t('experiments.tablesHelp')}
      </Option>
      <Option id="experiment-methods" label={t('experiments.methods')}
        checked={settings.method_reservation_policy === 'selected-documents-v1'}
        onChange={checked => update({ method_reservation_policy: checked ? 'selected-documents-v1' : 'current' })}>
        {t('experiments.methodsHelp')}
      </Option>
      <div>
        <label htmlFor="source-context" className="font-medium">{t('experiments.context')}</label>
        <select id="source-context" aria-describedby="source-context-help" className="mt-2 w-full rounded border bg-background p-2" value={context}
          onChange={event => update({ context_strategy: event.target.value as QueryRequest['context_strategy'] })}>
          {['none', 'metadata', 'structured', 'adaptive'].map(value =>
            <option key={value} value={value}>{t(`experiments.contextOptions.${value}`)}</option>)}
        </select>
        <p id="source-context-help" aria-live="polite" className="mt-2 text-muted-foreground leading-relaxed">{t(`experiments.contextHelp.${context}`)}</p>
      </div>
      <Option id="experiment-time" label={t('experiments.time')}
        checked={settings.temporal_policy === 'research'}
        onChange={checked => update({ temporal_policy: checked ? 'research' : 'current',
          ...(checked && context === 'none' ? { context_strategy: 'metadata' } : {}) })}>
        {t('experiments.timeHelp')}
      </Option>
      {context !== 'none' && <div>
        <label htmlFor="knowledge-cutoff" className="font-medium">{t('experiments.cutoff')}</label>
        <input id="knowledge-cutoff" type="date" className="mt-2 w-full rounded border bg-background p-2"
          value={settings.temporal_cutoff || ''} onChange={event => update({ temporal_cutoff: event.target.value || null })} />
        <ul className="ml-3 mt-1 list-disc pl-3 text-muted-foreground leading-relaxed"><li>
          {t('experiments.cutoffHelp')}
        </li></ul>
      </div>}
      <button type="button" className="self-start rounded border px-2 py-1.5 hover:bg-muted disabled:opacity-50"
        disabled={!active} onClick={() => update(experimentalSettingsOff)}>{t('experiments.disable')}</button>
    </div>
  </details>
}

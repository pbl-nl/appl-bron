import { useTranslation } from 'react-i18next'
import type { ContextAudit, RequestUsage } from '@/api/lightrag'

export default function RequestUsageDetails({ usage, audit }: { usage?: RequestUsage; audit?: ContextAudit }) {
  const { t, i18n } = useTranslation('retrieval')
  const count = (value: number) => value.toLocaleString(i18n.resolvedLanguage === 'en' ? 'en-GB' : 'nl-NL')
  if (!usage && !audit?.temporal?.cutoff) return null
  return (
    <details className="text-muted-foreground mt-4 rounded border px-3 py-2 text-xs leading-5">
      <summary className="cursor-pointer font-medium">{t('usage.title')}</summary>
      {audit?.temporal?.cutoff && <p className="mt-2">{t('usage.cutoff', { date: audit.temporal.cutoff })}</p>}
      {!!audit?.repair?.rounds && <p className="mt-2">{t('usage.repair')}</p>}
      {usage && <>
        <p className="mt-2">{t('usage.summary', { input: count(usage.input_tokens), output: count(usage.output_tokens), calls: count(usage.llm_call_count) })}</p>
        <dl className="mt-2 grid grid-cols-2 gap-x-3 gap-y-1">
          {usage.calls?.map((call, index) => <div className="contents" key={`${call.stage}-${index}`}>
            <dt>{t(`usage.stage.${call.stage}`, { defaultValue: t('usage.additional') })}</dt>
            <dd className="text-right tabular-nums">{call.input_tokens == null || call.output_tokens == null ? t('usage.unknown') : `${call.estimated ? '≈ ' : ''}${count(call.input_tokens + call.output_tokens)}`}</dd>
          </div>)}
        </dl>
        {usage.embedding_input_tokens_estimate != null && <p className="mt-2">{t('usage.embeddings', { amount: count(usage.embedding_input_tokens_estimate) })}</p>}
        {usage.request_ledger && <p className="mt-2">{t('usage.budget', { used: count(usage.request_ledger.charged_or_reserved_tokens), limit: count(usage.request_ledger.limit_tokens) })}</p>}
        {usage.cost != null && usage.currency && <p className="mt-2">{t('usage.cost', { amount: usage.cost.toLocaleString(i18n.resolvedLanguage === 'en' ? 'en-GB' : 'nl-NL', { maximumFractionDigits: 4 }), currency: usage.currency })}{usage.price_date ? t('usage.priceDate', { date: usage.price_date }) : ''}.</p>}
        <p className="mt-2">{usage.all_tokens_measured ? t('usage.measured') : t('usage.estimated')} {usage.request_ledger ? t('usage.noRetry') : t('usage.retryUnknown')} {t('usage.meter')}</p>
      </>}
    </details>
  )
}

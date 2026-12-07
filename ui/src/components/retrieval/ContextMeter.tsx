import { useTranslation } from 'react-i18next'
import type { ContextInfo, ContextUsage } from '@/api/lightrag'
import { contextMeter } from './conversation'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/Popover'

export default function ContextMeter({
  usage,
  info,
  pending = false,
  draft = false,
  unavailable = false
}: {
  usage: ContextUsage | null
  info: ContextInfo | null
  pending?: boolean
  draft?: boolean
  unavailable?: boolean
}) {
  const { t, i18n } = useTranslation('retrieval')
  const number = (value: number) => Math.round(value).toLocaleString(i18n.resolvedLanguage === 'en' ? 'en-GB' : 'nl-NL')
  const { tokens, limit, percent } = contextMeter(usage, info)
  return (
    <Popover>
      <PopoverTrigger asChild>
        <button
          type="button"
          className="text-muted-foreground hover:text-foreground focus-visible:outline-ring flex min-w-0 items-center gap-2 rounded text-[11px] focus-visible:outline-2"
          aria-label={t('context.explain')}
        >
          {percent !== null && (
            <span
              className="h-1 w-14 overflow-hidden rounded-full bg-slate-200 dark:bg-slate-700"
              role="progressbar"
              aria-label={t('context.used')}
              aria-valuemin={0}
              aria-valuemax={100}
              aria-valuenow={Math.round(percent * 10) / 10}
            >
              <span
                className="block h-full rounded-full bg-sky-700 transition-[width] duration-300"
                style={{ width: `${percent}%`, minWidth: tokens ? 2 : 0 }}
              />
            </span>
          )}
          <span className="truncate">
            {unavailable
              ? t('context.unavailable')
              : !usage
                ? pending
                  ? t('context.pending')
                  : t('context.notMeasured')
                : `${usage.estimated ? '≈ ' : ''}${number(tokens)}${limit ? ` / ${number(limit)}` : ''} tokens${limit ? '' : t('context.unknownLimit')}${pending ? t('context.updating') : ''}`}
          </span>
        </button>
      </PopoverTrigger>
      <PopoverContent
        align="end"
        avoidCollisions
        collisionPadding={12}
        className="w-80 rounded-xl text-xs leading-5"
      >
        <h3 className="mb-2 font-semibold">
          {draft ? t('context.next') : t('context.generation')}
        </h3>
        <p className="text-muted-foreground">
          {t('context.description')}
        </p>
        {usage?.source_context_pending && (
          <p className="mt-2 text-amber-800 dark:text-amber-300">
            {t('context.incomplete')}
          </p>
        )}
        {usage && (
          <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-1">
            {(
              [
                [t('context.history'), usage.history_tokens],
                [t('context.question'), usage.question_tokens],
                [t('context.evidence'), usage.evidence_tokens],
                [t('context.instructions'), usage.instruction_tokens],
                [t('context.answer'), usage.output_tokens]
              ] as [string, number | undefined][]
            )
              .filter(([, value]) => value !== undefined)
              .map(([label, value]) => (
                <div key={label} className="contents">
                  <dt>{label}</dt>
                  <dd className="text-right tabular-nums">{number(value || 0)}</dd>
                </div>
              ))}
          </dl>
        )}
        <p className="text-muted-foreground mt-3">
          {info?.model ? `Model: ${info.model}. ` : ''}
          {usage?.estimated
            ? t('context.estimated')
            : usage
              ? t('context.measured')
              : ''}
          {usage?.output_reserve_tokens
            ? t('context.reserved', { amount: number(usage.output_reserve_tokens) })
            : ''}
        </p>
        {!!usage?.excluded_history_messages && (
          <p className="mt-2 text-amber-800 dark:text-amber-300">
            {t('context.excluded', { count: usage.excluded_history_messages })}
          </p>
        )}
        {usage?.history_truncated && (
          <p className="mt-2 text-amber-800 dark:text-amber-300">
            {t('context.dropped', { count: usage.dropped_history_messages || 0 })}
          </p>
        )}
      </PopoverContent>
    </Popover>
  )
}

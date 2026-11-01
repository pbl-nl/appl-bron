import type { ContextInfo, ContextUsage } from '@/api/lightrag'
import { contextMeter } from './conversation'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/Popover'

const number = (value: number) => Math.round(value).toLocaleString('nl-NL')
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
  const { tokens, limit, percent } = contextMeter(usage, info)
  return (
    <Popover>
      <PopoverTrigger asChild>
        <button
          type="button"
          className="text-muted-foreground hover:text-foreground focus-visible:outline-ring flex min-w-0 items-center gap-2 rounded text-[11px] focus-visible:outline-2"
          aria-label="Contextgebruik: bekijk uitleg"
        >
          {percent !== null && (
            <span
              className="h-1 w-14 overflow-hidden rounded-full bg-slate-200 dark:bg-slate-700"
              role="progressbar"
              aria-label="Gebruikt contextvenster"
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
              ? 'Contextmeting niet beschikbaar'
              : !usage
                ? pending
                  ? 'Context meten…'
                  : 'Context nog niet gemeten'
                : `${usage.estimated ? '≈ ' : ''}${number(tokens)}${limit ? ` / ${number(limit)}` : ''} tokens${limit ? '' : ' · limiet niet bekend'}${pending ? ' · bijwerken…' : ''}`}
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
          {draft ? 'Context voor je volgende vraag' : 'Context van de antwoordgeneratie'}
        </h3>
        <p className="text-muted-foreground">
          De meter toont de context van de antwoordgeneratie: meegenomen gesprek, vraag,
          instructies, bronnen en gegenereerd antwoord. Aanvullende broncontroles tellen hier niet
          bij op.
        </p>
        {usage?.source_context_pending && (
          <p className="mt-2 text-amber-800 dark:text-amber-300">
            Bronnen worden pas na het zoeken toegevoegd. Deze schatting is daarom nog onvolledig.
          </p>
        )}
        {usage && (
          <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-1">
            {(
              [
                ['Gesprek', usage.history_tokens],
                ['Vraag', usage.question_tokens],
                ['Bronnen', usage.evidence_tokens],
                ['Instructies', usage.instruction_tokens],
                ['Gegenereerd antwoord', usage.output_tokens]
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
            ? 'Tokenaantallen zijn geschat.'
            : usage
              ? 'Het totaal is gebaseerd op gebruiksgegevens van de antwoordgeneratie.'
              : ''}
          {usage?.output_reserve_tokens
            ? ` Voor het antwoord is maximaal ${number(usage.output_reserve_tokens)} tokens gereserveerd.`
            : ''}
        </p>
        {!!usage?.excluded_history_messages && (
          <p className="mt-2 text-amber-800 dark:text-amber-300">
            {usage.excluded_history_messages} eerdere antwoorden zijn als bewijs uitgesloten omdat
            ze buiten de huidige bronselectie vallen. Je vragen blijven beschikbaar voor
            verwijzingen.
          </p>
        )}
        {usage?.history_truncated && (
          <p className="mt-2 text-amber-800 dark:text-amber-300">
            De oudste {usage.dropped_history_messages || ''} gespreksberichten passen niet meer in
            het venster en zijn weggelaten.
          </p>
        )}
      </PopoverContent>
    </Popover>
  )
}

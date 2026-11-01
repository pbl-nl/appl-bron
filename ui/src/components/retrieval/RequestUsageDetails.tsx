import type { ContextAudit, RequestUsage } from '@/api/lightrag'

const count = (value: number) => value.toLocaleString('nl-NL')
const stages: Record<string, string> = {
  planning: 'Vraag verduidelijken', selecting: 'Bronnen selecteren',
  selecting_followup: 'Aanvullende bronnen selecteren', calculating: 'Berekening',
  selection: 'Bronnen selecteren', calculation: 'Berekening', language_repair: 'Taalcorrectie',
  generation: 'Antwoord opstellen', review: 'Broncontrole'
}

export default function RequestUsageDetails({ usage, audit }: { usage?: RequestUsage; audit?: ContextAudit }) {
  if (!usage && !audit?.temporal?.cutoff) return null
  return (
    <details className="text-muted-foreground mt-4 rounded border px-3 py-2 text-xs leading-5">
      <summary className="cursor-pointer font-medium">Broncontext en gebruik van deze vraag</summary>
      {audit?.temporal?.cutoff && <p className="mt-2">Publicaties meegenomen tot en met {audit.temporal.cutoff}. De meetperiode kan hiervan verschillen.</p>}
      {!!audit?.repair?.rounds && <p className="mt-2">Voor ontbrekende onderbouwing is één aanvullende zoekronde uitgevoerd.</p>}
      {usage && <>
        <p className="mt-2">Geregistreerd modelgebruik: {count(usage.input_tokens)} invoertokens en {count(usage.output_tokens)} uitvoertokens, verdeeld over {count(usage.llm_call_count)} aanroepen. Dit omvat voorbereiding, antwoord en broncontrole.</p>
        <dl className="mt-2 grid grid-cols-2 gap-x-3 gap-y-1">
          {usage.calls?.map((call, index) => <div className="contents" key={`${call.stage}-${index}`}>
            <dt>{stages[call.stage] || 'Aanvullende verwerking'}</dt>
            <dd className="text-right tabular-nums">{call.input_tokens == null || call.output_tokens == null ? 'onbekend' : `${call.estimated ? '≈ ' : ''}${count(call.input_tokens + call.output_tokens)}`}</dd>
          </div>)}
        </dl>
        {usage.embedding_input_tokens_estimate != null && <p className="mt-2">Zoekvectoren: ongeveer {count(usage.embedding_input_tokens_estimate)} extra invoertokens.</p>}
        {usage.request_ledger && <p className="mt-2">Voor modelaanroepen is {count(usage.request_ledger.charged_or_reserved_tokens)} van {count(usage.request_ledger.limit_tokens)} tokens gebruikt of gereserveerd. Aanroepen zonder gebruiksgegevens behouden hun volledige reservering.</p>}
        {usage.cost != null && usage.currency && <p className="mt-2">Geschatte kosten: {usage.cost.toLocaleString('nl-NL', { maximumFractionDigits: 4 })} {usage.currency}{usage.price_date ? ` · tarieven van ${usage.price_date}` : ''}.</p>}
        <p className="mt-2">{usage.all_tokens_measured ? 'De geregistreerde tokenaantallen zijn gemeten.' : 'De telling bevat schattingen of ontbrekende gebruiksgegevens.'} {usage.request_ledger ? 'Automatische herhaalpogingen voor modelantwoorden staan uit; herhaalgebruik voor zoekvectoren is onbekend.' : 'Herhaalpogingen zonder gebruiksgegevens zijn niet meegerekend.'} De contextmeter toont afzonderlijk alleen de antwoordgeneratie.</p>
      </>}
    </details>
  )
}

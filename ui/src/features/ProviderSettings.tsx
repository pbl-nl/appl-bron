import { useEffect, useState } from 'react'
import { CheckCircle2, LoaderCircle } from 'lucide-react'
import Modal from '@/components/collection/Modal'
import Button from '@/components/ui/Button'
import { api } from '@/api/collections'

export type ProviderStatus = {
  provider: 'openai' | 'openai-compatible'
  api_base: string
  model: string
  embedding_api_base: string
  embedding_model: string
  embedding_dimensions: number
  embedding_locked: boolean
  personal_key: boolean
  suffix: string | null
  embedding_key: boolean
  use_chat_key: boolean
  embedding_suffix: string | null
  shared_key_available: boolean
  can_configure_provider: boolean
  setup_required: boolean
  database_ready: boolean
}
type Usage = {
  rows: {
    stage: string
    model: string
    input_tokens: number
    output_tokens: number
    unknown_calls: number
    calls: number
  }[]
}
const inputClass =
  'mt-1 w-full rounded-lg border border-slate-300 bg-background px-3 py-2.5 text-sm outline-none focus:border-sky-600 focus:ring-2 focus:ring-sky-100 disabled:bg-slate-100 disabled:text-slate-500 dark:border-slate-700'
const message = (error: unknown) =>
  error instanceof Error ? error.message : 'De instellingen konden niet worden opgeslagen.'
const openaiBase = 'https://api.openai.com/v1'

export default function ProviderSettings({
  onClose,
  firstRun = false
}: {
  onClose: () => void
  firstRun?: boolean
}) {
  const [settings, setSettings] = useState<ProviderStatus | null>(null)
  const [usage, setUsage] = useState<Usage | null>(null)
  const [tab, setTab] = useState<'provider' | 'usage'>('provider')
  const [provider, setProvider] = useState('openai')
  const [base, setBase] = useState(openaiBase)
  const [model, setModel] = useState('gpt-6-luna')
  const [embeddingBase, setEmbeddingBase] = useState(openaiBase)
  const [embeddingModel, setEmbeddingModel] = useState('text-embedding-3-small')
  const [key, setKey] = useState('')
  const [embeddingKey, setEmbeddingKey] = useState('')
  const [useChatKey, setUseChatKey] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const hydrate = (value: ProviderStatus) => {
    setSettings(value)
    setProvider(value.provider)
    setBase(value.api_base)
    setModel(value.model)
    setEmbeddingBase(value.embedding_api_base)
    setEmbeddingModel(value.embedding_model)
    setUseChatKey(value.use_chat_key)
  }
  useEffect(() => {
    let cancelled = false
    api<ProviderStatus>('/api/settings')
      .then((value) => {
        if (!cancelled) hydrate(value)
      })
      .catch((e) => {
        if (!cancelled) setError(message(e))
      })
    return () => {
      cancelled = true
    }
  }, [])
  useEffect(() => {
    if (tab !== 'usage') return
    let cancelled = false
    api<Usage>('/api/usage')
      .then((value) => {
        if (!cancelled) setUsage(value)
      })
      .catch((e) => {
        if (!cancelled) setError(message(e))
      })
    return () => {
      cancelled = true
    }
  }, [tab])
  const local = settings?.can_configure_provider
  const sameEndpoint = base.trim().replace(/\/$/, '') === embeddingBase.trim().replace(/\/$/, '')
  const save = async () => {
    setBusy(true)
    setError('')
    setNotice('')
    try {
      let value: ProviderStatus
      if (local) {
        value = await api<ProviderStatus>('/api/settings/provider', {
          method: 'PUT',
          timeoutMs: 60_000,
          body: JSON.stringify({
            provider,
            api_base: base,
            model,
            api_key: key,
            embedding_api_base: embeddingBase,
            embedding_model: embeddingModel,
            embedding_api_key: embeddingKey,
            use_chat_key: useChatKey && sameEndpoint
          })
        })
      } else {
        value = await api<ProviderStatus>('/api/settings/key', {
          method: 'PUT',
          body: JSON.stringify({ api_key: key })
        })
      }
      hydrate(value)
      setKey('')
      setEmbeddingKey('')
      setNotice(
        local
          ? 'Beide modellen werken. Je instellingen zijn opgeslagen; BRON is klaar voor je documenten.'
          : 'Je persoonlijke API-sleutel is versleuteld opgeslagen.'
      )
    } catch (e) {
      setError(message(e))
    } finally {
      setBusy(false)
    }
  }
  const remove = async () => {
    setBusy(true)
    setError('')
    setNotice('')
    try {
      hydrate(
        await api<ProviderStatus>('/api/settings/key', {
          method: 'PUT',
          body: JSON.stringify({ api_key: null })
        })
      )
      setNotice('Je persoonlijke API-sleutels zijn verwijderd.')
    } catch (e) {
      setError(message(e))
    } finally {
      setBusy(false)
    }
  }
  return (
    <Modal
      title={firstRun ? 'Welkom bij BRON · eerste installatie' : 'Modellen, API en verbruik'}
      onClose={() => {
        if (!busy) onClose()
      }}
    >
      <div className="mb-5 flex gap-5 border-b" role="tablist" aria-label="Instellingen">
        {(
          [
            ['provider', 'Modellen en API'],
            ['usage', 'Tokenverbruik']
          ] as const
        ).map(([id, label]) => (
          <button
            key={id}
            role="tab"
            disabled={busy}
            aria-selected={tab === id}
            onClick={() => setTab(id)}
            className={`border-b-2 pb-3 text-sm ${tab === id ? 'border-sky-800 font-semibold text-sky-900' : 'text-muted-foreground border-transparent'}`}
          >
            {label}
          </button>
        ))}
      </div>
      {error && (
        <p role="alert" className="mb-4 rounded-lg bg-red-50 p-3 text-sm text-red-800">
          {error}
        </p>
      )}
      {notice && (
        <p role="status" className="mb-4 rounded-lg bg-emerald-50 p-3 text-sm text-emerald-900">
          {notice}
        </p>
      )}
      {!settings && !error && (
        <p role="status" className="flex items-center gap-2 text-sm">
          <LoaderCircle className="size-4 animate-spin" />
          Instellingen laden…
        </p>
      )}
      {settings && tab === 'provider' && (
        <>
          {firstRun && (
            <p className="text-muted-foreground mb-4 text-sm leading-6">
              Kies de AI-provider die je wilt gebruiken. BRON gebruikt een taalmodel voor antwoorden
              en een embeddingmodel om passages te zoeken.
            </p>
          )}
          <div className="mb-5 flex items-center gap-2 rounded-lg bg-emerald-50 p-3 text-sm text-emerald-900">
            <CheckCircle2 className="size-4 shrink-0" />
            PostgreSQL is verbonden{local ? ' · alleen op deze computer' : ''}
          </div>
          {!local && (
            <p className="text-muted-foreground mb-4 text-sm">
              Je beheerder kiest de provider en modellen. Je kunt hieronder je eigen API-sleutel
              voor deze provider opslaan.
            </p>
          )}
          <form
            onSubmit={(event) => {
              event.preventDefault()
              void save()
            }}
            className="space-y-5"
          >
            <fieldset disabled={busy} className="space-y-4">
              <legend className="mb-3 text-sm font-semibold text-sky-900">
                1. Taalmodel voor antwoorden
              </legend>
              <label className="block text-sm font-medium" htmlFor="model-provider">
                Provider
                <select
                  id="model-provider"
                  value={provider}
                  disabled={!local}
                  className={inputClass}
                  onChange={(e) => {
                    const value = e.target.value
                    setProvider(value)
                    setKey('')
                    if (value === 'openai') {
                      setBase(openaiBase)
                      setModel('gpt-6-luna')
                      setUseChatKey(!settings.embedding_key && embeddingBase === openaiBase)
                    } else {
                      setBase('')
                      setModel('')
                      setUseChatKey(false)
                    }
                  }}
                >
                  <option value="openai">OpenAI</option>
                  <option value="openai-compatible">Andere OpenAI-compatibele API</option>
                </select>
              </label>
              <label className="block text-sm font-medium" htmlFor="model-api-base">
                API-basis-URL
                <input
                  id="model-api-base"
                  value={base}
                  type="url"
                  required
                  disabled={!local || provider === 'openai'}
                  onChange={(e) => setBase(e.target.value)}
                  placeholder="https://provider.example/v1"
                  className={inputClass}
                  autoComplete="off"
                  spellCheck={false}
                />
              </label>
              <label className="block text-sm font-medium" htmlFor="chat-model">
                Modelnaam
                <input
                  id="chat-model"
                  value={model}
                  required
                  disabled={!local}
                  onChange={(e) => setModel(e.target.value)}
                  className={inputClass}
                  autoComplete="off"
                  spellCheck={false}
                />
              </label>
              <label className="block text-sm font-medium" htmlFor="personal-key">
                API-sleutel voor het taalmodel
                <input
                  id="personal-key"
                  type="password"
                  value={key}
                  onChange={(e) => setKey(e.target.value)}
                  autoComplete="new-password"
                  spellCheck={false}
                  placeholder={
                    settings.personal_key
                      ? `Opgeslagen · eindigt op ${settings.suffix}`
                      : settings.shared_key_available
                        ? 'Organisatiesleutel beschikbaar'
                        : 'Plak je API-sleutel'
                  }
                  className={inputClass}
                />
              </label>
              {provider === 'openai-compatible' && (
                <p className="text-muted-foreground text-xs leading-5">
                  De provider moet de OpenAI Chat Completions-API ondersteunen. Vul de exacte
                  modelnaam in. Voor een lokale API zonder sleutel kun je een tijdelijke waarde
                  zoals “local” invullen.
                </p>
              )}
            </fieldset>
            <fieldset
              disabled={busy}
              className="space-y-4 rounded-xl border bg-slate-50/60 p-4 dark:bg-slate-900"
            >
              <legend className="px-1 text-sm font-semibold text-sky-900">
                2. Embeddingmodel voor zoeken
              </legend>
              <p className="text-muted-foreground text-xs leading-5">
                BRON gebruikt 1536 dimensies.{' '}
                {settings.embedding_locked
                  ? 'Dit model en deze API staan vast zolang deze installatie documenten bevat.'
                  : 'Na de eerste documentimport staan dit model en deze API vast om je zoekindex consistent te houden.'}
              </p>
              <label className="block text-sm font-medium" htmlFor="embedding-api-base">
                Embedding-API-basis-URL
                <input
                  id="embedding-api-base"
                  value={embeddingBase}
                  type="url"
                  required
                  disabled={!local || settings.embedding_locked}
                  onChange={(e) => setEmbeddingBase(e.target.value)}
                  className={inputClass}
                  autoComplete="off"
                  spellCheck={false}
                />
              </label>
              <label className="block text-sm font-medium" htmlFor="embedding-model">
                Embeddingmodel
                <input
                  id="embedding-model"
                  value={embeddingModel}
                  required
                  disabled={!local || settings.embedding_locked}
                  onChange={(e) => setEmbeddingModel(e.target.value)}
                  className={inputClass}
                  autoComplete="off"
                  spellCheck={false}
                />
              </label>
              {local && (
                <>
                  <label className="flex items-center gap-2 text-sm">
                    <input
                      type="checkbox"
                      checked={useChatKey && sameEndpoint}
                      disabled={!sameEndpoint}
                      onChange={(e) => setUseChatKey(e.target.checked)}
                    />
                    Dezelfde API-sleutel gebruiken
                  </label>
                  {(!useChatKey || !sameEndpoint) && (
                    <label className="block text-sm font-medium" htmlFor="embedding-key">
                      API-sleutel voor embeddings
                      <input
                        id="embedding-key"
                        type="password"
                        value={embeddingKey}
                        onChange={(e) => setEmbeddingKey(e.target.value)}
                        autoComplete="new-password"
                        spellCheck={false}
                        placeholder={
                          settings.embedding_key
                            ? `Opgeslagen · eindigt op ${settings.embedding_suffix}`
                            : 'Plak de sleutel voor deze API'
                        }
                        className={inputClass}
                      />
                    </label>
                  )}
                </>
              )}
            </fieldset>
            <p className="text-muted-foreground text-xs leading-5">
              Sleutels worden versleuteld opgeslagen en nooit opnieuw getoond.{' '}
              {local &&
                'Testen verstuurt één kort testbericht en één korte embeddingaanvraag naar je providers; hiervoor kunnen kleine API-kosten gelden.'}
            </p>
            {busy && (
              <p role="status" className="text-sm text-sky-900">
                Beide verbindingen testen… Dit duurt maximaal 45 seconden.
              </p>
            )}
            <div className="flex flex-wrap gap-2">
              <Button type="submit" disabled={busy || (!local && !key.trim())}>
                {busy && <LoaderCircle className="mr-2 size-4 animate-spin" />}
                {local ? 'Testen en opslaan' : 'Sleutel opslaan'}
              </Button>
              {notice && !settings.setup_required && (
                <Button type="button" variant="outline" onClick={onClose} disabled={busy}>
                  Verder naar BRON
                </Button>
              )}
              {settings.personal_key && (
                <Button type="button" variant="ghost" onClick={() => void remove()} disabled={busy}>
                  Eigen sleutels verwijderen
                </Button>
              )}
            </div>
          </form>
          {firstRun && settings.setup_required && (
            <button
              type="button"
              className="text-muted-foreground mt-5 text-xs underline"
              disabled={busy}
              onClick={onClose}
            >
              Later instellen · vragen en documentverwerking zijn dan nog niet beschikbaar
            </button>
          )}
        </>
      )}
      {tab === 'usage' && (
        <>
          <p className="text-muted-foreground text-xs font-medium tracking-wider uppercase">
            Deze maand · Amsterdam
          </p>
          <p className="my-3 text-3xl font-semibold">
            {(
              usage?.rows.reduce((sum, row) => sum + row.input_tokens + row.output_tokens, 0) || 0
            ).toLocaleString('nl-NL')}{' '}
            <span className="text-muted-foreground text-sm font-normal">tokens</span>
          </p>
          <p className="text-muted-foreground mb-4 text-xs leading-5">
            Gebruik voor vragen en documentverwerking, volgens je provider. Dit is geen
            factuurbedrag. Verbindingstests staan in het gebruiksoverzicht van je provider.
          </p>
          <div className="space-y-3">
            {usage?.rows.map((row, index) => (
              <div key={index} className="rounded-lg border p-3 text-sm">
                <p className="font-medium">
                  {row.model} ·{' '}
                  {row.stage.startsWith('ingestion')
                    ? 'Documentverwerking'
                    : row.stage === 'embedding'
                      ? 'Zoekvectoren'
                      : 'Vragen'}
                </p>
                <p className="text-muted-foreground mt-1 text-xs">
                  {row.input_tokens.toLocaleString('nl-NL')} invoer ·{' '}
                  {row.output_tokens.toLocaleString('nl-NL')} uitvoer · {row.calls} aanroepen
                </p>
                {row.unknown_calls > 0 && (
                  <p className="mt-1 text-xs text-amber-800">
                    Verbruik onbekend voor {row.unknown_calls} onderbroken aanroep(en).
                  </p>
                )}
              </div>
            ))}
          </div>
          {usage && !usage.rows.length && (
            <p className="text-muted-foreground mt-4 text-sm">
              Deze maand is nog geen verbruik geregistreerd.
            </p>
          )}
        </>
      )}
    </Modal>
  )
}

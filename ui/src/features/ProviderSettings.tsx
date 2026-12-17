import { useEffect, useState } from 'react'
import { CheckCircle2, LoaderCircle } from 'lucide-react'
import Modal from '@/components/collection/Modal'
import Button from '@/components/ui/Button'
import { api } from '@/api/collections'
import { useTranslation } from 'react-i18next'
import { translateApiMessage } from '@/lib/interfaceLanguage'

export type ProviderStatus = {
  provider: 'openai' | 'azure-openai' | 'openai-compatible'
  embedding_provider: 'openai' | 'azure-openai' | 'openai-compatible'
  api_base: string
  model: string
  embedding_api_base: string
  embedding_model: string
  embedding_dimensions: number
  embedding_locked: boolean
  document_count: number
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
    execution_mode?: 'quick' | 'batch'
    input_tokens: number
    output_tokens: number
    unknown_calls: number
    calls: number
  }[]
}
const inputClass =
  'mt-1 w-full rounded-lg border border-slate-300 bg-background px-3 py-2.5 text-sm outline-none focus:border-sky-600 focus:ring-2 focus:ring-sky-100 disabled:bg-slate-100 disabled:text-slate-500 dark:border-slate-700'
const message = (error: unknown) =>
  error instanceof Error ? error.message : 'provider.saveError'
const openaiBase = 'https://api.openai.com/v1'
const azureHosts = ['.openai.azure.com', '.cognitiveservices.azure.com', '.services.ai.azure.com']
// Mirrors the backend: any Azure resource URL resolves to its v1 API.
const normalizeBase = (value: string) => {
  try {
    const url = new URL(value.trim())
    const host = url.hostname.toLowerCase()
    if (url.protocol === 'https:' && azureHosts.some((suffix) => host.endsWith(suffix))) {
      return `https://${host}/openai/v1`
    }
  } catch {
    // Incomplete input is compared as typed.
  }
  return value.trim().replace(/\/$/, '')
}

export default function ProviderSettings({
  onClose,
  onDocumentsDeleted,
  firstRun = false
}: {
  onClose: () => void
  onDocumentsDeleted?: () => void
  firstRun?: boolean
}) {
  const { t, i18n } = useTranslation('settingsHelp')
  const locale = i18n.resolvedLanguage === 'en' ? 'en-GB' : 'nl-NL'
  const [settings, setSettings] = useState<ProviderStatus | null>(null)
  const [usage, setUsage] = useState<Usage | null>(null)
  const [tab, setTab] = useState<'provider' | 'usage'>('provider')
  const [provider, setProvider] = useState('openai')
  const [base, setBase] = useState(openaiBase)
  const [model, setModel] = useState('gpt-6-luna')
  const [embeddingProvider, setEmbeddingProvider] = useState('openai')
  const [embeddingBase, setEmbeddingBase] = useState(openaiBase)
  const [embeddingModel, setEmbeddingModel] = useState('text-embedding-3-small')
  const [key, setKey] = useState('')
  const [embeddingKey, setEmbeddingKey] = useState('')
  const [useChatKey, setUseChatKey] = useState(true)
  const [confirmDelete, setConfirmDelete] = useState(false)
  const [acknowledged, setAcknowledged] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const hydrate = (value: ProviderStatus) => {
    setSettings(value)
    setProvider(value.provider)
    setBase(value.api_base)
    setModel(value.model)
    setEmbeddingProvider(value.embedding_provider)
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
  const sameEndpoint = normalizeBase(base) === normalizeBase(embeddingBase)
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
            embedding_provider: embeddingProvider,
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
          ? 'provider.savedModels'
          : 'provider.savedPersonal'
      )
    } catch (e) {
      setError(message(e))
    } finally {
      setBusy(false)
    }
  }
  const deleteDocuments = async () => {
    if (!settings) return
    setBusy(true)
    setError('')
    setNotice('')
    try {
      hydrate(
        await api<ProviderStatus>('/api/settings/delete-documents', {
          method: 'POST',
          timeoutMs: 60_000,
          body: JSON.stringify({ confirm: true, document_count: settings.document_count })
        })
      )
      setConfirmDelete(false)
      setAcknowledged(false)
      setNotice('provider.documentsDeleted')
      onDocumentsDeleted?.()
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
      setNotice('provider.removed')
    } catch (e) {
      setError(message(e))
    } finally {
      setBusy(false)
    }
  }
  return (
    <Modal
      title={t(firstRun ? 'provider.welcome' : 'provider.title')}
      onClose={() => {
        if (!busy) onClose()
      }}
    >
      <div className="mb-5 flex gap-5 border-b" role="tablist" aria-label={t('provider.settings')}>
        {(
          [
            ['provider', t('provider.models')],
            ['usage', t('provider.usage')]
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
          {error === 'provider.saveError' ? t(error) : translateApiMessage(error)}
        </p>
      )}
      {notice && (
        <p role="status" className="mb-4 rounded-lg bg-emerald-50 p-3 text-sm text-emerald-900">
          {t(notice)}
        </p>
      )}
      {!settings && !error && (
        <p role="status" className="flex items-center gap-2 text-sm">
          <LoaderCircle className="size-4 animate-spin" />
          {t('provider.loading')}
        </p>
      )}
      {settings && tab === 'provider' && (
        <>
          {firstRun && (
            <p className="text-muted-foreground mb-4 text-sm leading-6">
              {t('provider.intro')}
            </p>
          )}
          <div className="mb-5 flex items-center gap-2 rounded-lg bg-emerald-50 p-3 text-sm text-emerald-900">
            <CheckCircle2 className="size-4 shrink-0" />
            {t('provider.database')}{local ? t('provider.localOnly') : ''}
          </div>
          {!local && (
            <p className="text-muted-foreground mb-4 text-sm">
              {t('provider.managed')}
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
                {t('provider.chatSection')}
              </legend>
              <label className="block text-sm font-medium" htmlFor="model-provider">
                {t('provider.provider')}
                <select
                  id="model-provider"
                  aria-describedby="model-provider-help"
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
                    } else if (value === 'azure-openai') {
                      // Azure uses deployment names; one resource usually serves both models.
                      setBase('')
                      setModel('')
                      if (!settings.embedding_locked) {
                        setEmbeddingProvider('azure-openai')
                        setEmbeddingBase('')
                        setEmbeddingModel('')
                        setUseChatKey(true)
                      } else {
                        setUseChatKey(false)
                      }
                    } else {
                      setBase('')
                      setModel('')
                      setUseChatKey(false)
                    }
                  }}
                >
                  <option value="openai">OpenAI</option>
                  <option value="azure-openai">Azure OpenAI</option>
                  <option value="openai-compatible">{t('provider.compatible')}</option>
                </select>
              </label>
              <p id="model-provider-help" aria-live="polite" className="text-muted-foreground text-xs leading-5">{t(`provider.help.${provider}`)}</p>
              <label className="block text-sm font-medium" htmlFor="model-api-base">
                {t(provider === 'azure-openai' ? 'provider.azureBase' : 'provider.base')}
                <input
                  id="model-api-base"
                  value={base}
                  type="url"
                  required
                  disabled={!local || provider === 'openai'}
                  onChange={(e) => {
                    const value = e.target.value
                    if (provider === 'azure-openai' && embeddingProvider === 'azure-openai' && !settings.embedding_locked && (embeddingBase === '' || embeddingBase === base)) {
                      setEmbeddingBase(value)
                    }
                    setBase(value)
                  }}
                  placeholder={provider === 'azure-openai' ? 'https://resource.openai.azure.com' : 'https://provider.example/v1'}
                  className={inputClass}
                  autoComplete="off"
                  spellCheck={false}
                />
              </label>
              <label className="block text-sm font-medium" htmlFor="chat-model">
                {t(provider === 'azure-openai' ? 'provider.deployment' : 'provider.model')}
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
                {t('provider.chatKey')}
                <input
                  id="personal-key"
                  type="password"
                  value={key}
                  onChange={(e) => setKey(e.target.value)}
                  autoComplete="new-password"
                  spellCheck={false}
                  placeholder={
                    settings.personal_key
                      ? t('provider.savedKey', { suffix: settings.suffix })
                      : settings.shared_key_available
                        ? t('provider.sharedKey')
                        : t('provider.pasteKey')
                  }
                  className={inputClass}
                />
              </label>
            </fieldset>
            <fieldset
              disabled={busy}
              className="space-y-4 rounded-xl border bg-slate-50/60 p-4 dark:bg-slate-900"
            >
              <legend className="px-1 text-sm font-semibold text-sky-900">
                {t('provider.embeddingSection')}
              </legend>
              <p className="text-muted-foreground text-xs leading-5">
                {t('provider.dimensions')}{' '}
                {settings.embedding_locked
                  ? t('provider.locked')
                  : t('provider.locksAfterImport')}
              </p>
              {local && settings.embedding_locked && (
                <div className="rounded-lg border border-red-200 bg-red-50/70 p-3 text-sm text-red-900 dark:border-red-900 dark:bg-red-950 dark:text-red-100">
                  {!confirmDelete ? (
                    <>
                      <p className="text-xs leading-5">{t('provider.deleteIntro')}</p>
                      <Button
                        type="button"
                        variant="outline"
                        className="mt-3 border-red-300 text-red-800 hover:bg-red-100"
                        onClick={() => setConfirmDelete(true)}
                      >
                        {t('provider.deleteDocuments')}
                      </Button>
                    </>
                  ) : (
                    <div role="alertdialog" aria-labelledby="delete-documents-title" aria-describedby="delete-documents-warning">
                      <p id="delete-documents-title" className="font-semibold">
                        {t('provider.deleteWarningTitle', { count: settings.document_count })}
                      </p>
                      <p id="delete-documents-warning" className="mt-2 text-xs leading-5">
                        {t('provider.deleteWarning')}
                      </p>
                      <label className="mt-3 flex items-start gap-2 text-xs leading-5">
                        <input
                          type="checkbox"
                          className="mt-0.5"
                          checked={acknowledged}
                          onChange={(e) => setAcknowledged(e.target.checked)}
                        />
                        {t('provider.deleteAcknowledge')}
                      </label>
                      <div className="mt-3 flex flex-wrap gap-2">
                        <Button
                          type="button"
                          variant="destructive"
                          disabled={busy || !acknowledged}
                          onClick={() => void deleteDocuments()}
                        >
                          {busy && <LoaderCircle className="mr-2 size-4 animate-spin" />}
                          {t('provider.deleteConfirm', { count: settings.document_count })}
                        </Button>
                        <Button
                          type="button"
                          variant="ghost"
                          disabled={busy}
                          onClick={() => {
                            setConfirmDelete(false)
                            setAcknowledged(false)
                          }}
                        >
                          {t('provider.cancel')}
                        </Button>
                      </div>
                    </div>
                  )}
                </div>
              )}
              <label className="block text-sm font-medium" htmlFor="embedding-provider">
                {t('provider.provider')}
                <select
                  id="embedding-provider"
                  aria-describedby="embedding-provider-help"
                  value={embeddingProvider}
                  disabled={!local || settings.embedding_locked}
                  className={inputClass}
                  onChange={(e) => {
                    const value = e.target.value
                    // An Azure embedding deployment usually lives in the chat model's resource.
                    const next =
                      value === 'openai'
                        ? openaiBase
                        : value === 'azure-openai' && provider === 'azure-openai'
                          ? base
                          : ''
                    setEmbeddingProvider(value)
                    setEmbeddingBase(next)
                    setEmbeddingModel(value === 'openai' ? 'text-embedding-3-small' : '')
                    setEmbeddingKey('')
                    setUseChatKey(next !== '' && normalizeBase(next) === normalizeBase(base))
                  }}
                >
                  <option value="openai">OpenAI</option>
                  <option value="azure-openai">Azure OpenAI</option>
                  <option value="openai-compatible">{t('provider.compatible')}</option>
                </select>
              </label>
              <p id="embedding-provider-help" aria-live="polite" className="text-muted-foreground text-xs leading-5">{t(`provider.embeddingHelp.${embeddingProvider}`)}</p>
              <label className="block text-sm font-medium" htmlFor="embedding-api-base">
                {t(embeddingProvider === 'azure-openai' ? 'provider.azureBase' : 'provider.embeddingBase')}
                <input
                  id="embedding-api-base"
                  value={embeddingBase}
                  type="url"
                  required
                  disabled={!local || settings.embedding_locked || embeddingProvider === 'openai'}
                  onChange={(e) => setEmbeddingBase(e.target.value)}
                  placeholder={embeddingProvider === 'azure-openai' ? 'https://resource.openai.azure.com' : 'https://provider.example/v1'}
                  className={inputClass}
                  autoComplete="off"
                  spellCheck={false}
                />
              </label>
              <label className="block text-sm font-medium" htmlFor="embedding-model">
                {t(embeddingProvider === 'azure-openai' ? 'provider.embeddingDeployment' : 'provider.embeddingModel')}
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
                    {t('provider.sameKey')}
                  </label>
                  {(!useChatKey || !sameEndpoint) && (
                    <label className="block text-sm font-medium" htmlFor="embedding-key">
                      {t('provider.embeddingKey')}
                      <input
                        id="embedding-key"
                        type="password"
                        value={embeddingKey}
                        onChange={(e) => setEmbeddingKey(e.target.value)}
                        autoComplete="new-password"
                        spellCheck={false}
                        placeholder={
                          settings.embedding_key
                            ? t('provider.savedKey', { suffix: settings.embedding_suffix })
                            : t('provider.pasteEmbeddingKey')
                        }
                        className={inputClass}
                      />
                    </label>
                  )}
                </>
              )}
            </fieldset>
            <p className="text-muted-foreground text-xs leading-5">
              {t('provider.keySafety')}{' '}
              {local &&
                t('provider.testCost')}
            </p>
            {busy && (
              <p role="status" className="text-sm text-sky-900">
                {t('provider.testing')}
              </p>
            )}
            <div className="flex flex-wrap gap-2">
              <Button type="submit" disabled={busy || (!local && !key.trim())}>
                {busy && <LoaderCircle className="mr-2 size-4 animate-spin" />}
                {t(local ? 'provider.testSave' : 'provider.saveKey')}
              </Button>
              {notice && !settings.setup_required && (
                <Button type="button" variant="outline" onClick={onClose} disabled={busy}>
                  {t('provider.continue')}
                </Button>
              )}
              {settings.personal_key && (
                <Button type="button" variant="ghost" onClick={() => void remove()} disabled={busy}>
                  {t('provider.removeKeys')}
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
              {t('provider.later')}
            </button>
          )}
        </>
      )}
      {tab === 'usage' && (
        <>
          <p className="text-muted-foreground text-xs font-medium tracking-wider uppercase">
            {t('provider.month')}
          </p>
          <p className="my-3 text-3xl font-semibold">
            {(
              usage?.rows.reduce((sum, row) => sum + row.input_tokens + row.output_tokens, 0) || 0
            ).toLocaleString(locale)}{' '}
            <span className="text-muted-foreground text-sm font-normal">{t('provider.tokens')}</span>
          </p>
          <p className="text-muted-foreground mb-4 text-xs leading-5">
            {t('provider.usageHelp')}
          </p>
          <div className="space-y-3">
            {usage?.rows.map((row, index) => (
              <div key={index} className="rounded-lg border p-3 text-sm">
                <p className="font-medium">
                  {row.model} ·{' '}
                  {row.stage.startsWith('ingestion')
                    ? t('provider.ingestion')
                    : row.stage === 'embedding'
                      ? t('provider.embeddings')
                      : t('provider.questions')}
                  {row.stage.startsWith('ingestion') && row.execution_mode === 'batch' && <span className="ml-2 rounded-full bg-sky-50 px-2 py-0.5 text-[11px] font-normal text-sky-800 dark:bg-sky-950 dark:text-sky-200">Batch</span>}
                </p>
                <p className="text-muted-foreground mt-1 text-xs">
                  {t('provider.rowUsage', { input: row.input_tokens.toLocaleString(locale), output: row.output_tokens.toLocaleString(locale), count: row.calls })}
                </p>
                {row.unknown_calls > 0 && (
                  <p className="mt-1 text-xs text-amber-800">
                    {t('provider.unknownUsage', { count: row.unknown_calls })}
                  </p>
                )}
              </div>
            ))}
          </div>
          {usage && !usage.rows.length && (
            <p className="text-muted-foreground mt-4 text-sm">
              {t('provider.emptyUsage')}
            </p>
          )}
        </>
      )}
    </Modal>
  )
}

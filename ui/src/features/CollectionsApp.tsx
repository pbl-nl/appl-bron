import { useCallback, useEffect, useRef, useState } from 'react'
import {
  ArrowLeft,
  ArrowRight,
  BookOpen,
  Check,
  ChevronRight,
  FolderOpen,
  FolderUp,
  Library,
  LoaderCircle,
  LogOut,
  Menu,
  MessageSquare,
  Plus,
  Search,
  Settings2,
  Upload,
  UserRound,
  ShieldCheck,
  Network
} from 'lucide-react'
import ThemeProvider from '@/components/ThemeProvider'
import Button from '@/components/ui/Button'
import RetrievalTesting from './RetrievalTesting'
import Administration from './Administration'
import CollectionGraph from './CollectionGraph'
import Modal from '@/components/collection/Modal'
import {
  api,
  ApiError,
  collectionPath,
  type Account,
  type Collection,
  type CollectionChat,
  type DocumentRow,
  type Job,
  type UploadResult
} from '@/api/collections'
import type { MessageWithError } from '@/components/retrieval/ChatMessage'
import { setDemoMode } from '@/lib/demoSession'
setDemoMode(true)

const message = (error: unknown) =>
  error instanceof Error ? error.message : 'De actie is niet gelukt.'
const inputClass =
  'w-full rounded-lg border border-slate-200 bg-background px-3 py-2.5 text-sm outline-none focus:border-sky-600 focus:ring-2 focus:ring-sky-100 dark:border-slate-700'

function SettingsModal({ onClose }: { onClose: () => void }) {
  const [tab, setTab] = useState('key'),
    [key, setKey] = useState(''),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(''),
    [notice, setNotice] = useState('')
  const [settings, setSettings] = useState<{
    personal_key: boolean
    suffix: string | null
    shared_key_available: boolean
    source: string
  } | null>(null)
  const [usage, setUsage] = useState<{
    rows: {
      stage: string
      model: string
      credential_source: string
      input_tokens: number
      output_tokens: number
      cached_tokens: number
      unknown_calls: number
      calls: number
    }[]
  } | null>(null)
  useEffect(() => {
    let cancelled = false
    Promise.all([api<typeof settings>('/api/settings'), api<typeof usage>('/api/usage')])
      .then(([s, u]) => {
        if (!cancelled) {
          setSettings(s)
          setUsage(u)
        }
      })
      .catch((e) => {
        if (!cancelled) setError(message(e))
      })
    return () => {
      cancelled = true
    }
  }, [])
  const save = async (value: string | null) => {
    setBusy(true)
    setError('')
    setNotice('')
    try {
      setSettings(
        await api('/api/settings/key', { method: 'PUT', body: JSON.stringify({ api_key: value }) })
      )
      setKey('')
      setNotice(
        value
          ? 'Je persoonlijke API-sleutel is opgeslagen.'
          : 'Je persoonlijke API-sleutel is verwijderd.'
      )
    } catch (e) {
      setError(message(e))
    } finally {
      setBusy(false)
    }
  }
  const total = usage?.rows.reduce((sum, row) => sum + row.input_tokens + row.output_tokens, 0) || 0
  return (
    <Modal title="Mijn instellingen" onClose={onClose}>
      <div className="mb-6 flex gap-2 border-b" role="tablist">
        {[
          ['key', 'API-sleutel'],
          ['usage', 'Tokenverbruik']
        ].map(([id, label]) => (
          <button
            key={id}
            role="tab"
            aria-selected={tab === id}
            onClick={() => setTab(id)}
            className={`border-b-2 px-3 pb-3 text-sm ${tab === id ? 'border-sky-800 font-semibold text-sky-900' : 'text-muted-foreground border-transparent'}`}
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
        <p role="status" className="mb-4 rounded-lg bg-emerald-50 p-3 text-sm text-emerald-800">
          {notice}
        </p>
      )}
      {tab === 'key' ? (
        <>
          <p className="text-muted-foreground mb-5 text-sm leading-6">
            Gebruik de sleutel van je organisatie of stel je eigen OpenAI API-sleutel in. Je eigen
            sleutel wordt gebruikt voor je vragen en voor bestanden die jij laat verwerken.
          </p>
          <div className="mb-5 rounded-xl bg-slate-50 p-4 text-sm dark:bg-slate-900">
            <span className="font-medium">Actieve sleutel</span>
            <p className="text-muted-foreground mt-1">
              {settings?.personal_key
                ? `Persoonlijk · eindigt op ${settings.suffix}`
                : settings?.shared_key_available
                  ? 'Organisatie'
                  : 'Nog geen sleutel beschikbaar'}
            </p>
          </div>
          <form
            onSubmit={(e) => {
              e.preventDefault()
              void save(key)
            }}
          >
            <label htmlFor="personal-key" className="mb-2 block text-sm font-medium">
              Persoonlijke API-sleutel
            </label>
            <input
              id="personal-key"
              type="password"
              autoComplete="new-password"
              spellCheck={false}
              value={key}
              onChange={(e) => setKey(e.target.value)}
              placeholder="Plak je API-sleutel"
              className={inputClass}
            />
            <p className="text-muted-foreground mt-2 text-xs leading-5">
              Je sleutel wordt versleuteld opgeslagen en wordt niet opnieuw getoond. Andere
              gebruikers kunnen hem niet gebruiken.
            </p>
            <div className="mt-5 flex flex-wrap gap-2">
              <Button type="submit" disabled={busy || key.trim().length < 20}>
                {busy ? <LoaderCircle className="mr-2 size-4 animate-spin" /> : null}Sleutel opslaan
              </Button>
              {settings?.personal_key && (
                <Button
                  type="button"
                  variant="outline"
                  disabled={busy}
                  onClick={() => void save(null)}
                >
                  Eigen sleutel verwijderen
                </Button>
              )}
            </div>
          </form>
        </>
      ) : (
        <>
          <p className="text-muted-foreground text-xs font-medium tracking-wider uppercase">
            Deze maand · Amsterdam
          </p>
          <p className="mt-2 text-3xl font-semibold">
            {total.toLocaleString('nl-NL')}{' '}
            <span className="text-muted-foreground text-sm font-normal">tokens</span>
          </p>
          <p className="text-muted-foreground mt-2 mb-5 text-xs leading-5">
            Gebruik voor vragen én documentverwerking, op basis van de aantallen die de provider
            terugstuurt. Dit is geen factuurbedrag.
          </p>
          <div className="space-y-3">
            {usage?.rows.map((row, index) => (
              <div key={index} className="rounded-lg border p-3 text-sm">
                <div className="flex justify-between gap-3">
                  <span className="font-medium">
                    {row.stage.startsWith('ingestion')
                      ? 'Documentverwerking'
                      : row.stage === 'embedding'
                        ? 'Zoekvectoren'
                        : 'Vragen'}{' '}
                    · {row.credential_source === 'personal' ? 'eigen sleutel' : 'organisatie'}
                  </span>
                  <span>{(row.input_tokens + row.output_tokens).toLocaleString('nl-NL')}</span>
                </div>
                <p className="text-muted-foreground mt-1 text-xs">
                  {row.input_tokens.toLocaleString('nl-NL')} invoer ·{' '}
                  {row.output_tokens.toLocaleString('nl-NL')} uitvoer · {row.calls} aanroepen
                </p>
                {row.unknown_calls > 0 && (
                  <p className="mt-1 text-xs text-amber-800">
                    Voor {row.unknown_calls} onderbroken aanroep(en) is het verbruik onbekend.
                  </p>
                )}
              </div>
            ))}
            {!usage?.rows.length && (
              <p className="text-muted-foreground rounded-xl bg-slate-50 p-4 text-sm">
                Deze maand is nog geen verbruik geregistreerd.
              </p>
            )}
          </div>
        </>
      )}
    </Modal>
  )
}

function CollectionPicker({
  collections,
  onOpen,
  onManage,
  busy
}: {
  collections: Collection[]
  onOpen: (id: string) => void
  onManage: () => void
  busy: boolean
}) {
  const [kind, setKind] = useState<'organisation' | 'personal' | null>(null),
    [selected, setSelected] = useState('')
  const options = collections.filter((c) => c.kind === kind)
  return (
    <div className="mx-auto flex min-h-full w-full max-w-3xl flex-col justify-center px-5 py-10 md:px-10">
      <p className="text-[11px] font-semibold tracking-[.18em] text-sky-800 uppercase">
        BRON · Jouw kennis, binnen handbereik
      </p>
      <h1 className="mt-3 text-3xl leading-tight font-semibold tracking-tight md:text-4xl">
        Waar wil je je vraag op baseren?
      </h1>
      <p className="text-muted-foreground mt-4 max-w-xl text-[15px] leading-7">
        Kies een kenniscollectie om een gesprek te beginnen. Daarna kun je de publicaties kiezen die
        je wilt raadplegen.
      </p>
      <div className="mt-8 grid gap-4 sm:grid-cols-2">
        {(
          [
            {
              id: 'organisation',
              title: 'Kennis van de organisatie',
              description: 'Verken de gedeelde publicaties en collecties.',
              Icon: Library
            },
            {
              id: 'personal',
              title: 'Mijn eigen kennis',
              description: 'Stel vragen over documenten die je zelf hebt toegevoegd.',
              Icon: FolderOpen
            }
          ] as const
        ).map(({ id, title, description, Icon }) => (
          <button
            key={id}
            aria-pressed={kind === id}
            disabled={busy}
            onClick={() => {
              setKind(id)
              setSelected('')
            }}
            className={`relative rounded-2xl border p-6 text-left transition focus-visible:outline-2 focus-visible:outline-sky-700 ${kind === id ? 'border-sky-700 bg-sky-50/60 ring-1 ring-sky-700 dark:bg-sky-950' : 'bg-background border-slate-200 hover:border-sky-400 dark:border-slate-700'}`}
          >
            <div className="mb-5 flex items-center justify-between text-sky-800">
              <Icon className="size-6" />
              {kind === id && <Check className="size-5" />}
            </div>
            <span className="block text-base font-semibold">{title}</span>
            <span className="text-muted-foreground mt-2 block text-sm leading-6">
              {description}
            </span>
            <span className="text-muted-foreground mt-5 block text-xs">
              {collections.filter((c) => c.kind === id).length}{' '}
              {collections.filter((c) => c.kind === id).length === 1 ? 'collectie' : 'collecties'}
            </span>
          </button>
        ))}
      </div>
      {kind && (
        <div className="bg-background mt-6 rounded-xl border p-5">
          <label htmlFor="start-collection" className="mb-2 block text-sm font-medium">
            Welke collectie wil je raadplegen?
          </label>
          {options.length ? (
            <>
              <select
                id="start-collection"
                className={inputClass}
                value={selected}
                onChange={(e) => setSelected(e.target.value)}
              >
                <option value="">Selecteer een collectie</option>
                {options.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name} · {c.document_count} publicaties
                  </option>
                ))}
              </select>
              <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
                <button
                  className="text-xs text-sky-800 underline underline-offset-4"
                  onClick={onManage}
                >
                  Collecties bekijken en bestanden toevoegen
                </button>
                <Button
                  disabled={
                    !selected || busy || !collections.find((c) => c.id === selected)?.document_count
                  }
                  onClick={() => onOpen(selected)}
                >
                  Begin gesprek
                  <ArrowRight className="ml-2 size-4" />
                </Button>
              </div>
              {selected && !collections.find((c) => c.id === selected)?.document_count && (
                <p className="mt-3 text-xs text-amber-800">
                  Deze collectie bevat nog geen verwerkte publicaties. Voeg eerst bestanden toe via
                  Collecties.
                </p>
              )}
            </>
          ) : (
            <>
              <p className="text-muted-foreground text-sm">
                Je hebt nog geen {kind === 'personal' ? 'persoonlijke' : 'gedeelde'} collecties.
              </p>
              <Button className="mt-4" onClick={onManage}>
                <Plus className="mr-2 size-4" />
                Naar mijn collecties
              </Button>
            </>
          )}
        </div>
      )}
    </div>
  )
}

function CollectionLibrary({
  collections,
  account,
  refresh,
  onQuery,
  onGraph
}: {
  collections: Collection[]
  account: Account
  refresh: () => Promise<void>
  onQuery: (id: string) => void
  onGraph: (collection: Collection) => void
}) {
  const [selected, setSelected] = useState<Collection | null>(null),
    [create, setCreate] = useState(false),
    [name, setName] = useState(''),
    [kind, setKind] = useState<'personal' | 'organisation'>('personal'),
    [busy, setBusy] = useState(false),
    [error, setError] = useState('')
  const [documents, setDocuments] = useState<DocumentRow[]>([]),
    [jobs, setJobs] = useState<Job[]>([]),
    [search, setSearch] = useState(''),
    [results, setResults] = useState<UploadResult[]>([])
  const [pollError, setPollError] = useState('')
  const [serverFolder, setServerFolder] = useState(false),
    [locations, setLocations] = useState<string[]>([]),
    [location, setLocation] = useState(''),
    [folderPath, setFolderPath] = useState('')
  useEffect(() => {
    if (!selected) return
    const current = collections.find((c) => c.id === selected.id)
    if (!current) {
      setSelected(null)
      setDocuments([])
      setJobs([])
      setError('Je hebt geen toegang meer tot deze collectie.')
    } else if (
      current.can_write !== selected.can_write ||
      current.name !== selected.name ||
      current.visibility !== selected.visibility
    )
      setSelected(current)
  }, [collections, selected])
  const fileInput = useRef<HTMLInputElement>(null),
    folderInput = useRef<HTMLInputElement>(null)
  const load = useCallback(async () => {
    if (!selected) return
    const value = await api<{ documents: DocumentRow[]; jobs: Job[] }>(
      collectionPath(selected.id, '/documents')
    )
    setDocuments(value.documents)
    setJobs(value.jobs)
  }, [selected])
  useEffect(() => {
    if (!selected) return
    let cancelled = false
    const tick = async () => {
      try {
        const value = await api<{ documents: DocumentRow[]; jobs: Job[] }>(
          collectionPath(selected.id, '/documents')
        )
        if (!cancelled) {
          setDocuments(value.documents)
          setJobs(value.jobs)
          setPollError('')
        }
      } catch (e) {
        if (!cancelled) setPollError(message(e))
      }
    }
    void tick()
    const timer = window.setInterval(tick, 3000)
    return () => {
      cancelled = true
      clearInterval(timer)
    }
  }, [selected])
  const addCollection = async () => {
    setBusy(true)
    setError('')
    try {
      const c = await api<Collection>('/api/collections', {
        method: 'POST',
        body: JSON.stringify({ name, kind })
      })
      await refresh()
      setSelected(c)
      setCreate(false)
      setName('')
      setDocuments([])
      setJobs([])
    } catch (e) {
      setError(message(e))
    } finally {
      setBusy(false)
    }
  }
  const upload = async (files: FileList | null) => {
    if (!selected || !files?.length) return
    setBusy(true)
    setError('')
    setResults([])
    try {
      if (
        files.length > 500 ||
        Array.from(files).reduce((n, f) => n + f.size, 0) > 500 * 1024 * 1024
      )
        throw new Error('Selecteer maximaal 500 bestanden en 500 MB per upload.')
      const form = new FormData()
      for (const file of Array.from(files))
        form.append('files', file, file.webkitRelativePath || file.name)
      const value = await api<{ files: UploadResult[] }>(collectionPath(selected.id, '/uploads'), {
        method: 'POST',
        body: form
      })
      setResults(value.files)
      await load()
      await refresh()
    } catch (e) {
      setError(message(e))
    } finally {
      setBusy(false)
      if (fileInput.current) fileInput.current.value = ''
      if (folderInput.current) folderInput.current.value = ''
    }
  }
  const openServerFolder = async () => {
    setServerFolder(true)
    setError('')
    try {
      const value = await api<{ locations: string[] }>('/api/import-locations')
      setLocations(value.locations)
      setLocation(value.locations[0] || '')
    } catch (e) {
      setError(message(e))
    }
  }
  const importServerFolder = async () => {
    if (!selected) return
    setBusy(true)
    setError('')
    try {
      const value = await api<{ files: UploadResult[] }>(
        collectionPath(selected.id, '/import-folder'),
        { method: 'POST', body: JSON.stringify({ location, path: folderPath }) }
      )
      setResults(value.files)
      setServerFolder(false)
      await load()
      await refresh()
    } catch (e) {
      setError(message(e))
    } finally {
      setBusy(false)
    }
  }
  const pending = documents.filter((d) => ['pending', 'processing'].includes(d.status)).length
  const visible = documents.filter((d) =>
    `${d.title} ${d.filename} ${d.folder}`.toLocaleLowerCase().includes(search.toLocaleLowerCase())
  )
  return (
    <div className="mx-auto w-full max-w-5xl px-5 py-8 md:px-10">
      {selected ? (
        <>
          <button
            className="text-muted-foreground hover:text-foreground mb-5 flex items-center gap-2 text-sm"
            onClick={() => {
              setSelected(null)
              setResults([])
              setSearch('')
              setError('')
              void refresh()
            }}
          >
            <ArrowLeft className="size-4" />
            Alle collecties
          </button>
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <p className="text-xs text-sky-800">
                {selected.kind === 'personal'
                  ? 'Persoonlijke collectie · alleen voor jou'
                  : selected.visibility === 'organisation'
                    ? 'Organisatiecollectie · gedeeld binnen de organisatie'
                    : 'Organisatiecollectie · beperkte toegang'}
              </p>
              <h1 className="mt-2 text-2xl font-semibold tracking-tight">{selected.name}</h1>
              <p className="text-muted-foreground mt-2 text-sm">
                {documents.filter((d) => d.status === 'processed').length} publicaties beschikbaar
                {pending ? ` · ${pending} in verwerking` : ''}
              </p>
            </div>
            <div className="flex flex-wrap gap-2">
              <Button variant="outline" disabled={busy} onClick={() => onGraph(selected)}>
                <Network className="mr-2 size-4" />
                Kennisgraaf bekijken
              </Button>
              <Button
                disabled={!documents.some((d) => d.status === 'processed') || busy}
                onClick={() => onQuery(selected.id)}
              >
                <MessageSquare className="mr-2 size-4" />
                Stel een vraag
              </Button>
            </div>
          </div>
          {selected.can_write && (
            <section className="mt-7 rounded-2xl border bg-slate-50/60 p-5 dark:bg-slate-900/40">
              <h2 className="text-sm font-semibold">Kennis toevoegen</h2>
              <p className="text-muted-foreground mt-1 text-xs leading-5">
                PDF, Word, tekst, Markdown en CSV/TSV. Maximaal 50 MB per bestand. Mappen worden
                inclusief submappen verwerkt; dubbele bestanden tellen één keer.
              </p>
              <div className="mt-4 flex flex-wrap gap-3">
                <Button
                  variant="outline"
                  className="bg-background"
                  disabled={busy}
                  onClick={() => fileInput.current?.click()}
                >
                  <Upload className="mr-2 size-4" />
                  Bestand kiezen
                </Button>
                <Button
                  variant="outline"
                  className="bg-background"
                  disabled={busy}
                  onClick={() => folderInput.current?.click()}
                >
                  <FolderUp className="mr-2 size-4" />
                  Map kiezen
                </Button>
                <button
                  className="px-1 text-xs text-sky-800 underline underline-offset-4 disabled:opacity-50"
                  disabled={busy}
                  onClick={() => void openServerFolder()}
                >
                  Servermap importeren
                </button>
              </div>
              <input
                ref={fileInput}
                type="file"
                className="hidden"
                aria-label="Bestand uploaden"
                accept=".pdf,.docx,.txt,.md,.csv,.tsv"
                onChange={(e) => void upload(e.target.files)}
              />
              <input
                ref={(element) => {
                  folderInput.current = element
                  element?.setAttribute('webkitdirectory', '')
                }}
                type="file"
                multiple
                className="hidden"
                aria-label="Map uploaden"
                onChange={(e) => void upload(e.target.files)}
              />
              {busy && (
                <p role="status" className="mt-4 flex items-center gap-2 text-sm">
                  <LoaderCircle className="size-4 animate-spin" />
                  Bestanden overdragen…
                </p>
              )}
            </section>
          )}
          {results.length > 0 && (
            <details className="mt-4 rounded-lg border px-4 py-3 text-xs">
              <summary className="cursor-pointer font-medium">
                {results.filter((r) => r.status === 'pending').length} toegevoegd ·{' '}
                {results.filter((r) => r.status === 'duplicate').length} al aanwezig ·{' '}
                {results.filter((r) => r.status === 'skipped').length} overgeslagen
              </summary>
              <ul className="mt-3 max-h-44 space-y-2 overflow-auto">
                {results.map((r, i) => (
                  <li key={i}>
                    {r.filename} —{' '}
                    {r.reason ||
                      (r.status === 'duplicate'
                        ? 'Al aanwezig'
                        : r.status === 'pending'
                          ? 'In wachtrij'
                          : r.status)}
                  </li>
                ))}
              </ul>
            </details>
          )}
          <div className="relative mt-7">
            <Search className="text-muted-foreground absolute top-3 left-3 size-4" />
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              aria-label="Zoeken in documenten"
              placeholder="Zoek op titel, bestandsnaam of map"
              className={`${inputClass} pl-10`}
            />
          </div>
          <div className="mt-4 overflow-hidden rounded-xl border">
            {visible.map((doc) => {
              const job = jobs.find((j) => j.document_id === doc.id)
              return (
                <div key={doc.id} className="flex items-start gap-3 border-b p-4 last:border-b-0">
                  <BookOpen className="mt-1 size-4 shrink-0 text-sky-800" />
                  <div className="min-w-0 flex-1">
                    <p className="text-sm font-medium break-words">{doc.title}</p>
                    <p className="text-muted-foreground mt-1 text-xs break-words">
                      {doc.folder ? doc.folder + '/' : ''}
                      {doc.filename}
                    </p>
                    {job?.error && (
                      <p className="mt-2 text-xs leading-5 text-red-800">{job.error}</p>
                    )}
                  </div>
                  <div className="max-w-[40%] text-right">
                    <span
                      className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[11px] ${doc.status === 'processed' ? 'bg-emerald-50 text-emerald-800' : doc.status === 'failed' ? 'bg-red-50 text-red-800' : 'bg-sky-50 text-sky-800'}`}
                    >
                      {doc.status === 'processing' && (
                        <LoaderCircle className="size-3 shrink-0 animate-spin" />
                      )}
                      {doc.status === 'processed' ? 'Beschikbaar' : job?.stage || 'In wachtrij'}
                    </span>
                    {job?.status === 'failed' && selected.can_write && (
                      <button
                        className="mt-2 block w-full text-xs text-sky-800 underline"
                        disabled={busy}
                        onClick={() => {
                          setBusy(true)
                          setError('')
                          void api(collectionPath(selected.id, `/jobs/${job.id}/retry`), {
                            method: 'POST',
                            body: '{}'
                          })
                            .then(load)
                            .catch((e) => setError(message(e)))
                            .finally(() => setBusy(false))
                        }}
                      >
                        Opnieuw proberen
                      </button>
                    )}
                  </div>
                </div>
              )
            })}
            {!visible.length && (
              <p className="text-muted-foreground p-8 text-center text-sm">
                {documents.length
                  ? 'Geen documenten gevonden.'
                  : 'Deze collectie is nog leeg. Voeg een bestand of een map toe om te beginnen.'}
              </p>
            )}
          </div>
        </>
      ) : (
        <>
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <p className="text-xs font-semibold tracking-wider text-sky-800 uppercase">
                Bibliotheek
              </p>
              <h1 className="mt-2 text-3xl font-semibold tracking-tight">Mijn collecties</h1>
              <p className="text-muted-foreground mt-3 text-sm leading-6">
                Beheer je eigen documenten en bekijk de kennis die je organisatie deelt.
              </p>
            </div>
            <Button onClick={() => setCreate(true)}>
              <Plus className="mr-2 size-4" />
              Nieuwe collectie
            </Button>
          </div>
          {(['organisation', 'personal'] as const).map((type) => (
            <section key={type} className="mt-9">
              <h2 className="mb-4 text-sm font-semibold">
                {type === 'organisation' ? 'Kennis van de organisatie' : 'Mijn eigen kennis'}
              </h2>
              <div className="grid gap-3 sm:grid-cols-2">
                {collections
                  .filter((c) => c.kind === type)
                  .map((c) => (
                    <button
                      key={c.id}
                      onClick={() => {
                        setSelected(c)
                        setDocuments([])
                        setJobs([])
                        setError('')
                      }}
                      className="group bg-background rounded-xl border p-5 text-left transition hover:border-sky-400"
                    >
                      <div className="flex items-center justify-between">
                        <FolderOpen className="size-5 text-sky-800" />
                        <ChevronRight className="text-muted-foreground size-4 group-hover:text-sky-800" />
                      </div>
                      <h3 className="mt-4 font-semibold">{c.name}</h3>
                      <p className="text-muted-foreground mt-1 text-xs leading-5">
                        {c.description ||
                          (type === 'personal'
                            ? 'Alleen jij hebt toegang tot deze collectie.'
                            : 'Gedeeld binnen je organisatie.')}
                      </p>
                      <p className="text-muted-foreground mt-4 text-xs">
                        {c.document_count} publicaties
                        {c.pending_count ? ` · ${c.pending_count} in verwerking` : ''}
                      </p>
                    </button>
                  ))}
              </div>
              {!collections.some((c) => c.kind === type) && (
                <p className="text-muted-foreground rounded-xl border border-dashed p-6 text-sm">
                  {type === 'personal'
                    ? 'Maak een persoonlijke collectie om je eigen bestanden toe te voegen.'
                    : 'Er zijn nog geen organisatiecollecties beschikbaar.'}
                </p>
              )}
            </section>
          ))}
        </>
      )}
      {pollError && (
        <p role="status" className="mt-5 text-sm text-amber-800">
          De verbinding is tijdelijk onderbroken. De status wordt automatisch opnieuw opgehaald.
        </p>
      )}
      {error && (
        <p
          role="alert"
          className="mt-5 rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-800"
        >
          {error}
        </p>
      )}
      {create && (
        <Modal
          title="Nieuwe collectie"
          onClose={() => {
            if (!busy) setCreate(false)
          }}
        >
          <form
            onSubmit={(e) => {
              e.preventDefault()
              void addCollection()
            }}
          >
            <label htmlFor="collection-name" className="mb-2 block text-sm font-medium">
              Naam
            </label>
            <input
              id="collection-name"
              autoFocus
              required
              maxLength={160}
              className={inputClass}
              placeholder="Bijvoorbeeld: mijn literatuuronderzoek"
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
            {account.can_create_organisation && (
              <>
                <label htmlFor="collection-kind" className="mt-5 mb-2 block text-sm font-medium">
                  Zichtbaarheid
                </label>
                <select
                  id="collection-kind"
                  className={inputClass}
                  value={kind}
                  onChange={(e) => setKind(e.target.value as typeof kind)}
                >
                  <option value="personal">Persoonlijk — alleen voor mij</option>
                  <option value="organisation">Organisatie — gedeeld met collega’s</option>
                </select>
              </>
            )}
            <p className="text-muted-foreground mt-3 text-xs leading-5">
              {kind === 'personal'
                ? 'Je bestanden en gesprekken zijn alleen voor jou toegankelijk.'
                : 'Deze collectie begint met beperkte toegang. Een administrator stelt bij Collectierechten in welke groepen de kennis mogen gebruiken.'}
            </p>
            {error && (
              <p role="alert" className="mt-3 text-sm text-red-800">
                {error}
              </p>
            )}
            <Button type="submit" className="mt-6" disabled={busy || !name.trim()}>
              Collectie maken
            </Button>
          </form>
        </Modal>
      )}
      {serverFolder && (
        <Modal
          title="Map vanaf de server importeren"
          onClose={() => {
            if (!busy) setServerFolder(false)
          }}
        >
          {locations.length ? (
            <form
              onSubmit={(e) => {
                e.preventDefault()
                void importServerFolder()
              }}
            >
              <label className="mb-2 block text-sm font-medium" htmlFor="server-location">
                Importlocatie
              </label>
              <select
                id="server-location"
                className={inputClass}
                value={location}
                onChange={(e) => setLocation(e.target.value)}
              >
                {locations.map((l) => (
                  <option key={l}>{l}</option>
                ))}
              </select>
              <label className="mt-5 mb-2 block text-sm font-medium" htmlFor="folder-path">
                Map of mappad binnen deze locatie
              </label>
              <input
                id="folder-path"
                className={inputClass}
                value={folderPath}
                onChange={(e) => setFolderPath(e.target.value)}
                placeholder="Leeg laten voor de hele locatie"
              />
              <p className="text-muted-foreground mt-3 text-xs leading-5">
                Alle ondersteunde documenten in deze map en de submappen worden toegevoegd.
              </p>
              {error && (
                <p className="mt-3 text-sm text-red-800" role="alert">
                  {error}
                </p>
              )}
              <Button type="submit" className="mt-6" disabled={busy}>
                Map importeren
              </Button>
            </form>
          ) : (
            <p className="text-muted-foreground text-sm leading-6">
              Er zijn nog geen servermappen voor jouw account beschikbaar. Je kunt met ‘Map kiezen’
              wel een map op je eigen computer uploaden. Een beheerder kan een serverlocatie aan je
              account toewijzen.
            </p>
          )}
        </Modal>
      )}
    </div>
  )
}

export default function CollectionsApp() {
  const [account, setAccount] = useState<Account | null>(null),
    [collections, setCollections] = useState<Collection[]>([]),
    [chats, setChats] = useState<CollectionChat[]>([]),
    [chat, setChat] = useState<CollectionChat | null>(null)
  const [view, setView] = useState<'new' | 'library' | 'chat' | 'admin' | 'graph'>('new'),
    [loading, setLoading] = useState(true),
    [busy, setBusy] = useState(false),
    [saving, setSaving] = useState(false),
    [error, setError] = useState(''),
    [settings, setSettings] = useState(false),
    [sidebar, setSidebar] = useState(false),
    [saveError, setSaveError] = useState('')
  const [graphCollection, setGraphCollection] = useState<Collection | null>(null)
  const chatRef = useRef<CollectionChat | null>(null),
    pending = useRef<Record<string, unknown> | null>(null)
  const blocked = busy || saving || !!saveError
  const refresh = useCallback(async () => {
    try {
      const [user, value, history] = await Promise.all([
        api<Account>('/api/me'),
        api<{ collections: Collection[] }>('/api/collections'),
        api<{ chats: CollectionChat[] }>('/api/chats')
      ])
      setAccount(user)
      setCollections(value.collections)
      setChats(history.chats)
      setView((current) => (current === 'admin' && !user.is_admin ? 'new' : current))
      const current = chatRef.current
      if (current && !value.collections.some((c) => c.id === current.collection_id)) {
        chatRef.current = null
        pending.current = null
        setChat(null)
        setSaveError('')
        setBusy(false)
        setView('new')
        setError('De toegang tot de collectie van dit gesprek is gewijzigd.')
      }
    } catch (e) {
      if (e instanceof ApiError && [401, 403].includes(e.status)) {
        setAccount(null)
        setCollections([])
        setChats([])
        setChat(null)
        setGraphCollection(null)
        chatRef.current = null
        pending.current = null
        setSaveError('')
        setBusy(false)
        setView('new')
      }
      throw e
    }
  }, [])
  useEffect(() => {
    if (!account) return
    const update = () => void refresh().catch((e) => setError(message(e)))
    const timer = window.setInterval(update, 30000)
    window.addEventListener('focus', update)
    return () => {
      window.clearInterval(timer)
      window.removeEventListener('focus', update)
    }
  }, [Boolean(account), refresh])
  useEffect(() => {
    if (graphCollection && !collections.some((c) => c.id === graphCollection.id)) {
      setGraphCollection(null)
      setView('library')
      setError('Deze collectie is niet meer beschikbaar.')
    }
  }, [collections, graphCollection])
  useEffect(() => {
    let cancelled = false
    Promise.all([
      api<Account>('/api/me'),
      api<{ collections: Collection[] }>('/api/collections'),
      api<{ chats: CollectionChat[] }>('/api/chats')
    ])
      .then(([user, cs, hs]) => {
        if (!cancelled) {
          setAccount(user)
          setCollections(cs.collections)
          setChats(hs.chats)
        }
      })
      .catch((e) => {
        if (!cancelled) setError(message(e))
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [])
  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => {
      if (busy || saving || pending.current) {
        e.preventDefault()
        e.returnValue = ''
      }
    }
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [busy, saving])
  const open = (value: CollectionChat) => {
    chatRef.current = value
    setChat(value)
    setView('chat')
    setSidebar(false)
    setSaveError('')
    pending.current = null
  }
  const upsert = (value: CollectionChat) =>
    setChats((items) => [value, ...items.filter((c) => c.id !== value.id)])
  const start = async (collection_id: string) => {
    setBusy(true)
    setError('')
    try {
      const value = await api<CollectionChat>('/api/chats', {
        method: 'POST',
        body: JSON.stringify({ collection_id })
      })
      open(value)
      upsert(value)
    } catch (e) {
      setError(message(e))
    } finally {
      setBusy(false)
    }
  }
  const switchChat = async (id: string) => {
    if (blocked) return
    setBusy(true)
    setError('')
    try {
      open(await api<CollectionChat>('/api/chats/' + id))
    } catch (e) {
      setError(message(e))
    } finally {
      setBusy(false)
    }
  }
  const save = async (fields: Record<string, unknown>) => {
    const current = chatRef.current
    if (!current) throw new Error('Open eerst een gesprek.')
    pending.current = fields
    setSaving(true)
    setSaveError('')
    try {
      const value = await api<CollectionChat>('/api/chats/' + current.id, {
        method: 'PATCH',
        body: JSON.stringify({ ...fields, revision: current.revision })
      })
      chatRef.current = value
      setChat(value)
      upsert(value)
      pending.current = null
    } catch (e) {
      setSaveError(message(e))
      throw e
    } finally {
      setSaving(false)
    }
  }
  const saveMessages = async (messages: MessageWithError[]) => {
    const first = messages.find((m) => m.role === 'user')
    await save({
      messages,
      ...(chatRef.current?.title === 'Nieuw gesprek' && first
        ? { title: first.content.slice(0, 90) }
        : {})
    })
  }
  const navigate = (next: 'new' | 'library' | 'admin') => {
    if (blocked) return
    setView(next)
    setSidebar(false)
    setError('')
    void refresh().catch((e) => setError(message(e)))
  }
  const active = collections.find((c) => c.id === chat?.collection_id)
  return (
    <ThemeProvider>
      <main className="bg-background text-foreground flex h-dvh flex-col overflow-hidden">
        <header className="flex min-h-16 shrink-0 items-center gap-3 border-b px-4 md:px-6">
          <Button
            variant="ghost"
            size="icon"
            className="md:hidden"
            aria-label="Navigatie openen"
            onClick={() => setSidebar((v) => !v)}
          >
            <Menu className="size-5" />
          </Button>
          <img src="/webui/scp-logo.svg" alt="SCP" className="h-10 w-auto" />
          <span className="border-l pl-3 text-xl font-bold tracking-[.12em] text-sky-900 dark:text-sky-200">
            BRON
          </span>
          <span className="text-muted-foreground hidden text-xs sm:block">Kennis verkennen</span>
          <div className="ml-auto flex items-center gap-2">
            <span className="text-muted-foreground hidden max-w-[30vw] truncate text-xs sm:block">
              {account?.email}
            </span>
            {account?.development && (
              <span className="hidden rounded-full bg-amber-50 px-2 py-1 text-[10px] text-amber-800 lg:block">
                Lokale ontwikkelomgeving
              </span>
            )}
            <Button
              variant="ghost"
              size="icon"
              aria-label="Mijn instellingen"
              onClick={() => setSettings(true)}
              disabled={!account}
            >
              <UserRound className="size-4" />
            </Button>
          </div>
        </header>
        <div className="relative flex min-h-0 flex-1">
          {sidebar && (
            <button
              aria-label="Navigatie sluiten"
              className="absolute inset-0 z-30 bg-slate-950/25 md:hidden"
              onClick={() => setSidebar(false)}
            />
          )}
          <aside
            className={`${sidebar ? 'flex' : 'hidden'} absolute inset-y-0 left-0 z-40 w-64 shrink-0 flex-col border-r bg-slate-50 md:static md:flex dark:bg-slate-950`}
            aria-label="Navigatie"
          >
            <div className="space-y-1 p-3 pt-5">
              <Button
                className="w-full justify-start gap-2"
                disabled={blocked || !account}
                onClick={() => navigate('new')}
              >
                <Plus className="size-4" />
                Nieuw gesprek
              </Button>
              <button
                disabled={blocked || !account}
                onClick={() => navigate('library')}
                className={`mt-2 flex w-full items-center gap-2 rounded-lg px-3 py-3 text-sm disabled:opacity-50 ${view === 'library' ? 'bg-sky-100 font-medium text-sky-950' : 'text-slate-600 hover:bg-slate-100'}`}
              >
                <Library className="size-4" />
                Collecties
              </button>
              {account?.is_admin && (
                <button
                  disabled={blocked}
                  onClick={() => navigate('admin')}
                  className={`flex w-full items-center gap-2 rounded-lg px-3 py-3 text-sm disabled:opacity-50 ${view === 'admin' ? 'bg-sky-100 font-medium text-sky-950' : 'text-slate-600 hover:bg-slate-100'}`}
                >
                  <ShieldCheck className="size-4" />
                  Beheer
                </button>
              )}
            </div>
            <p className="text-muted-foreground px-5 pt-3 pb-2 text-[11px] font-semibold tracking-wider uppercase">
              Mijn gesprekken
            </p>
            <nav className="min-h-0 flex-1 space-y-1 overflow-y-auto px-2 pb-4">
              {chats.map((item) => (
                <button
                  key={item.id}
                  disabled={blocked}
                  onClick={() => void switchChat(item.id)}
                  aria-current={view === 'chat' && chat?.id === item.id ? 'page' : undefined}
                  className={`flex w-full items-start gap-2 rounded-xl p-3 text-left disabled:opacity-50 ${view === 'chat' && chat?.id === item.id ? 'bg-sky-100 text-sky-950 dark:bg-sky-950' : 'hover:bg-slate-100 dark:hover:bg-slate-900'}`}
                >
                  <MessageSquare className="mt-0.5 size-3.5 shrink-0" />
                  <span className="min-w-0">
                    <span className="block truncate text-sm">{item.title}</span>
                    <span className="mt-1 block truncate text-[10px] opacity-65">
                      {collections.find((c) => c.id === item.collection_id)?.name || 'Collectie'}
                    </span>
                  </span>
                </button>
              ))}
              {!chats.length && !loading && (
                <p className="text-muted-foreground px-3 py-3 text-xs leading-5">
                  Je gesprekken verschijnen hier. Elk gesprek blijft gekoppeld aan zijn collectie.
                </p>
              )}
            </nav>
            <div className="border-t p-3">
              <button
                className="text-muted-foreground flex w-full items-center gap-2 rounded-lg px-3 py-2 text-xs hover:bg-slate-100"
                onClick={() => setSettings(true)}
                disabled={!account}
              >
                <Settings2 className="size-4" />
                Instellingen en verbruik
              </button>
              {!account?.development && (
                <a
                  href="/api/logout"
                  className="text-muted-foreground mt-1 flex items-center gap-2 px-3 py-2 text-xs"
                >
                  <LogOut className="size-4" />
                  Uitloggen
                </a>
              )}
            </div>
          </aside>
          <section className="flex min-w-0 flex-1 flex-col">
            {error && (
              <div role="alert" className="m-4 rounded-lg bg-red-50 p-3 text-sm text-red-800">
                {error}
              </div>
            )}
            {saveError && (
              <div role="alert" className="m-3 rounded-lg bg-amber-50 p-3 text-xs text-amber-950">
                <p>{saveError} Je wijzigingen blijven in dit venster.</p>
                <div className="mt-2 flex gap-4">
                  <button
                    className="underline"
                    disabled={saving}
                    onClick={() => {
                      if (pending.current) void save(pending.current).catch(() => {})
                    }}
                  >
                    Opslaan opnieuw proberen
                  </button>
                  <button
                    className="underline"
                    disabled={saving || busy}
                    onClick={() => {
                      if (
                        chat &&
                        window.confirm(
                          'De opgeslagen versie laden? Niet-opgeslagen wijzigingen vervallen.'
                        )
                      )
                        void api<CollectionChat>('/api/chats/' + chat.id)
                          .then(open)
                          .catch((e) => setError(message(e)))
                    }}
                  >
                    Opgeslagen versie laden
                  </button>
                </div>
              </div>
            )}
            {loading ? (
              <div className="text-muted-foreground flex flex-1 items-center justify-center gap-2 text-sm">
                <LoaderCircle className="size-4 animate-spin" />
                Je omgeving laden…
              </div>
            ) : view === 'new' ? (
              <div className="min-h-0 flex-1 overflow-auto">
                <CollectionPicker
                  collections={collections}
                  busy={blocked}
                  onOpen={(id) => void start(id)}
                  onManage={() => navigate('library')}
                />
              </div>
            ) : view === 'admin' && account?.is_admin ? (
              <div className="min-h-0 flex-1 overflow-auto">
                <Administration onChanged={refresh} />
              </div>
            ) : view === 'graph' && graphCollection ? (
              <div className="min-h-0 flex-1 overflow-auto">
                <CollectionGraph
                  key={graphCollection.id}
                  collection={graphCollection}
                  onBack={() => navigate('library')}
                />
              </div>
            ) : view === 'library' && account ? (
              <div className="min-h-0 flex-1 overflow-auto">
                <CollectionLibrary
                  collections={collections}
                  account={account}
                  refresh={refresh}
                  onQuery={(id) => void start(id)}
                  onGraph={(collection) => {
                    setGraphCollection(collection)
                    setView('graph')
                    setSidebar(false)
                  }}
                />
              </div>
            ) : chat ? (
              <>
                <div className="flex items-center gap-2 border-b px-5 py-2.5">
                  <span className="min-w-0 flex-1 truncate text-sm font-medium">{chat.title}</span>
                  <span
                    role="status"
                    className="text-muted-foreground flex items-center gap-1 text-[11px]"
                  >
                    {saving ? (
                      <>
                        <LoaderCircle className="size-3 animate-spin" />
                        Opslaan…
                      </>
                    ) : (
                      <>
                        <Check className="size-3" />
                        Opgeslagen
                      </>
                    )}
                  </span>
                </div>
                <div className="min-h-0 flex-1">
                  <RetrievalTesting
                    key={chat.id}
                    session={{
                      initialMessages: chat.messages,
                      documentIds: chat.document_ids,
                      collectionId: chat.collection_id,
                      collectionName: active?.name || 'Collectie',
                      chatId: chat.id,
                      blocked: saving || !!saveError,
                      chatEnabled: true,
                      limits: {
                        max_query_chars: 8000,
                        max_history_messages: 100,
                        max_history_chars: 150000
                      },
                      saveMessages,
                      changeSelection: async (document_ids) => {
                        await save({ document_ids })
                      },
                      onBusyChange: setBusy,
                      onNew: () => navigate('new')
                    }}
                  />
                </div>
              </>
            ) : null}
          </section>
        </div>
        {settings && <SettingsModal onClose={() => setSettings(false)} />}
      </main>
    </ThemeProvider>
  )
}

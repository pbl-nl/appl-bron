import { useTranslation } from 'react-i18next'
import { collectionText as tr, translateApiMessage } from '@/lib/interfaceLanguage'
import { lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react'
import LanguageSelector from '@/components/LanguageSelector'
import {
  ArrowLeft,
  ArrowRight,
  BookOpen,
  Check,
  Clock3,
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
  ListChecks,
  UserRound,
  ShieldCheck,
  Network
} from 'lucide-react'
import ThemeProvider from '@/components/ThemeProvider'
import Button from '@/components/ui/Button'
import RetrievalTesting from './RetrievalTesting'
const Administration = lazy(() => import('./Administration'))
import type { ProviderStatus } from './ProviderSettings'
const ProviderSettings = lazy(() => import('./ProviderSettings'))
const CollectionGraph = lazy(() => import('./CollectionGraph'))
import IngestionOverview from './IngestionOverview'
import IngestionProgress from '@/components/collection/IngestionProgress'
import UploadModeSelector from '@/components/collection/UploadModeSelector'
import Modal from '@/components/collection/Modal'
import { prepareUpload, uploadForm } from '@/components/collection/uploads'
import { CollectionRequestScope } from '@/components/collection/requestScope'
import { advanceIngestionWatch, collectionAfterIngestion, ingestionLabel, ingestionTotals, isWaiting, type IngestionWatch } from '@/components/collection/ingestion'
import { useIngestionMonitor } from '@/hooks/useIngestionMonitor'
import type { IngestionCapabilities, IngestionCollection, IngestionMode } from '@/api/ingestion'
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
  error instanceof Error ? translateApiMessage(error.message) : tr("De actie is niet gelukt.")
const inputClass =
  'w-full rounded-lg border border-slate-200 bg-background px-3 py-2.5 text-sm outline-none focus:border-sky-600 focus:ring-2 focus:ring-sky-100 dark:border-slate-700'

function ScreenLoading() {
  useTranslation('collections')
  return <p role="status" className="p-5 text-sm text-muted-foreground">{tr('Je omgeving laden…')}</p>
}

function CollectionPicker({
  collections,
  onOpen,
  onManage,
  selected,
  onSelect,
  busy
}: {
  collections: Collection[]
  onOpen: (id: string) => void
  onManage: () => void
  selected: string
  onSelect: (id: string) => void
  busy: boolean
}) {
  useTranslation('collections')
  const [kind, setKind] = useState<'organisation' | 'personal' | null>(null)
  const selectedKind = collections.find((collection) => collection.id === selected)?.kind
  useEffect(() => {
    if (selectedKind) setKind(selectedKind)
  }, [selectedKind])
  const options = collections.filter((c) => c.kind === kind)
  return (
    <div className="mx-auto flex min-h-full w-full max-w-3xl flex-col justify-center px-5 py-10 md:px-10">
      <p className="text-[11px] font-semibold tracking-[.18em] text-sky-800 uppercase">{tr("BRON · Jouw kennis, binnen handbereik")}{" "}</p>
      <h1 className="mt-3 text-3xl leading-tight font-semibold tracking-tight md:text-4xl">{tr("Waar wil je je vraag op baseren?")}{" "}</h1>
      <p className="text-muted-foreground mt-4 max-w-xl text-[15px] leading-7">{tr("Kies een kenniscollectie om een gesprek te beginnen. Daarna kun je de publicaties kiezen die je wilt raadplegen.")}{" "}</p>
      <div className="mt-8 grid gap-4 sm:grid-cols-2">
        {(
          [
            {
              id: 'organisation',
              title: tr("Kennis van de organisatie"),
              description: tr("Verken de gedeelde publicaties en collecties."),
              Icon: Library
            },
            {
              id: 'personal',
              title: tr("Mijn eigen kennis"),
              description: tr("Stel vragen over documenten die je zelf hebt toegevoegd."),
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
              onSelect('')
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
              {collections.filter((c) => c.kind === id).length === 1 ? tr("collectie") : tr("collecties")}
            </span>
          </button>
        ))}
      </div>
      {kind && (
        <div className="bg-background mt-6 rounded-xl border p-5">
          <label htmlFor="start-collection" className="mb-2 block text-sm font-medium">{tr("Welke collectie wil je raadplegen?")}{" "}</label>
          {options.length ? (
            <>
              <select
                id="start-collection"
                className={inputClass}
                value={selected}
                onChange={(e) => onSelect(e.target.value)}
              >
                <option value="">{tr("Selecteer een collectie")}</option>
                {options.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name} · {c.document_count}{" "}{tr("beschikbaar")}{c.pending_count ? ` · ${c.pending_count} ${tr('in verwerking')}` : ''}
                  </option>
                ))}
              </select>
              <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
                <button
                  className="text-xs text-sky-800 underline underline-offset-4"
                  onClick={onManage}
                >{tr("Collecties bekijken en bestanden toevoegen")}{" "}</button>
                <Button
                  disabled={
                    !selected || busy || !collections.find((c) => c.id === selected)?.document_count
                  }
                  onClick={() => onOpen(selected)}
                >{tr("Begin gesprek")}{" "}<ArrowRight className="ml-2 size-4" />
                </Button>
              </div>
              {selected && !collections.find((c) => c.id === selected)?.document_count && (
                <p className="mt-3 text-xs text-amber-800">{tr("Deze collectie bevat nog geen verwerkte publicaties. Voeg eerst bestanden toe via Collecties.")}{" "}</p>
              )}
            </>
          ) : (
            <>
              <p className="text-muted-foreground text-sm">
                {tr(kind === 'personal' ? 'Je hebt nog geen persoonlijke collecties.' : 'Je hebt nog geen gedeelde collecties.')}
              </p>
              <Button className="mt-4" onClick={onManage}>
                <Plus className="mr-2 size-4" />{tr("Naar mijn collecties")}{" "}</Button>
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
  onGraph,
  onProcessing,
  onQueued,
  onTransferChange,
  onBackgroundError,
  settingsOpen,
  openRequest
}: {
  collections: Collection[]
  account: Account
  refresh: () => Promise<void>
  onQuery: (id: string) => void
  onGraph: (collection: Collection) => void
  onProcessing: () => void
  onQueued: (collection: string) => void
  onTransferChange: (count: number) => void
  onBackgroundError: (error: string) => void
  settingsOpen: boolean
  openRequest: { id: string; sequence: number } | null
}) {
  useTranslation('collections')
  const [selected, setSelectedValue] = useState<Collection | null>(null),
    [create, setCreate] = useState(false),
    [name, setName] = useState(''),
    [kind, setKind] = useState<'personal' | 'organisation'>('personal'),
    [busy, setBusy] = useState(false),
    [error, setError] = useState('')
  const requestScope = useRef(new CollectionRequestScope()).current
  requestScope.permissions(collections.map((collection) => collection.id))
  requestScope.select(selected?.id || null)
  const setSelected = useCallback((collection: Collection | null) => {
    requestScope.select(collection?.id || null)
    setSelectedValue(collection)
  }, [requestScope])
  const [documents, setDocuments] = useState<DocumentRow[]>([]),
    [jobs, setJobs] = useState<Job[]>([]),
    [search, setSearch] = useState(''),
    [results, setResults] = useState<UploadResult[]>([])
  const [pollError, setPollError] = useState('')
  const [mode, setMode] = useState<IngestionMode>('quick')
  const [capabilities, setCapabilities] = useState<IngestionCapabilities | null>(null)
  const uploadBlocked = busy || (mode === 'batch' && !capabilities?.batch.available)
  useEffect(() => {
    if (!selected?.can_write || settingsOpen) return
    const controller = new AbortController()
    const update = () => {
      void api<IngestionCapabilities>('/api/ingestion/capabilities', { signal: controller.signal })
        .then((value) => { if (!controller.signal.aborted) setCapabilities(value) })
        .catch(() => { if (!controller.signal.aborted) setCapabilities({ batch: { available: false, reason_code: 'unavailable' } }) })
    }
    setCapabilities(null)
    update()
    window.addEventListener('focus', update)
    return () => { controller.abort(); window.removeEventListener('focus', update) }
  }, [selected?.id, selected?.can_write, settingsOpen])
  const openedRequest = useRef(-1)
  useEffect(() => {
    if (!openRequest || openedRequest.current === openRequest.sequence) return
    const collection = collections.find((item) => item.id === openRequest.id)
    if (!collection) return
    openedRequest.current = openRequest.sequence
    setSelected(collection)
    setDocuments([])
    setJobs([])
    setResults([])
    setSearch('')
    setError('')
  }, [openRequest, collections])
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
      setResults([])
      setError(tr("Je hebt geen toegang meer tot deze collectie."))
    } else if (
      current.can_write !== selected.can_write ||
      current.name !== selected.name ||
      current.visibility !== selected.visibility
    )
      setSelected(current)
  }, [collections, selected])
  const fileInput = useRef<HTMLInputElement>(null),
    folderInput = useRef<HTMLInputElement>(null)
  const uploadRequest = useRef<AbortController | null>(null)
  const [uploadCount, setUploadCount] = useState(0)
  const [uploadDestination, setUploadDestination] = useState('')
  useEffect(() => { onTransferChange(uploadCount) }, [uploadCount, onTransferChange])
  useEffect(() => () => {
    uploadRequest.current?.abort()
    requestScope.select(null)
    requestScope.permissions([])
  }, [requestScope])
  const load = useCallback(async () => {
    if (!selected) return
    const request = requestScope.capture(selected.id)
    await requestScope.read(request,
      () => api<{ documents: DocumentRow[]; jobs: Job[] }>(collectionPath(request.collectionId, '/documents')),
      (value) => { setDocuments(value.documents); setJobs(value.jobs) })
  }, [selected, requestScope])
  useEffect(() => {
    if (!selected) return
    let cancelled = false
    let timer: ReturnType<typeof setTimeout>
    const controller = new AbortController()
    const request = requestScope.capture(selected.id)
    const tick = async () => {
      try {
        await requestScope.read(request,
          () => api<{ documents: DocumentRow[]; jobs: Job[] }>(collectionPath(request.collectionId, '/documents'), { signal: controller.signal }),
          (value) => {
            if (!cancelled) {
              setDocuments(value.documents)
              setJobs(value.jobs)
              setPollError('')
            }
          })
      } catch (e) {
        if (!cancelled && requestScope.accepts(request)) setPollError(message(e))
      } finally {
        if (!cancelled) timer = setTimeout(tick, 3000)
      }
    }
    void tick()
    return () => {
      cancelled = true
      controller.abort()
      clearTimeout(timer)
    }
  }, [selected, requestScope])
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
  const upload = async (selection: FileList | null) => {
    if (!selected || uploadBlocked || uploadRequest.current || !selection?.length) return
    const destination = selected
    const request = requestScope.capture(destination.id)
    setBusy(true)
    setError('')
    onBackgroundError('')
    setResults([])
    const controller = new AbortController()
    uploadRequest.current = controller
    try {
      const { files, skipped } = prepareUpload(selection)
      setResults(skipped)
      if (!files.length) return
      setUploadCount(files.length)
      setUploadDestination(destination.name)
      const form = uploadForm(files, mode)
      const value = await api<{ files: UploadResult[] }>(collectionPath(destination.id, '/uploads'), {
        method: 'POST',
        body: form,
        signal: controller.signal,
        timeoutMs: 300_000
      })
      if (requestScope.accepts(request)) setResults([...value.files, ...skipped])
      if (value.files.some((file) => file.status === 'pending')) onQueued(destination.id)
      setUploadCount(0)
      uploadRequest.current = null
      await Promise.all([load(), refresh()])
    } catch (e) {
      const failure = controller.signal.aborted
        ? tr("Overdracht afgebroken. Bestanden die al zijn ontvangen kunnen nog worden verwerkt; controleer de documentstatus.")
        : message(e)
      onBackgroundError(failure)
    } finally {
      uploadRequest.current = null
      setUploadCount(0)
      setUploadDestination('')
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
    if (!selected || uploadBlocked) return
    const destination = selected
    const request = requestScope.capture(destination.id)
    setBusy(true)
    setError('')
    onBackgroundError('')
    try {
      const value = await api<{ files: UploadResult[] }>(
        collectionPath(destination.id, '/import-folder'),
        { method: 'POST', body: JSON.stringify({ location, path: folderPath, mode }) }
      )
      if (requestScope.accepts(request)) setResults(value.files)
      if (value.files.some((file) => file.status === 'pending')) onQueued(destination.id)
      setServerFolder(false)
      await load()
      await refresh()
    } catch (e) {
      if (requestScope.accepts(request)) setError(message(e))
      onBackgroundError(message(e))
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
            disabled={busy}
            onClick={() => {
              setSelected(null)
              setResults([])
              setSearch('')
              setError('')
              void refresh().catch((e) => setError(message(e)))
            }}
          >
            <ArrowLeft className="size-4" />{tr("Alle collecties")}{" "}</button>
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <p className="text-xs text-sky-800">
                {selected.kind === 'personal'
                  ? tr("Persoonlijke collectie · alleen voor jou")
                  : selected.visibility === 'organisation'
                    ? tr("Organisatiecollectie · gedeeld binnen de organisatie")
                    : tr("Organisatiecollectie · beperkte toegang")}
              </p>
              <h1 className="mt-2 text-2xl font-semibold tracking-tight">{selected.name}</h1>
              <p className="text-muted-foreground mt-2 text-sm">
                {documents.filter((d) => d.status === 'processed').length}{" "}{tr("publicaties beschikbaar")}{" "}{pending ? ` · ${pending} ${tr('in verwerking')}` : ''}
              </p>
            </div>
            <div className="flex flex-wrap gap-2">
              <Button variant="outline" disabled={busy} onClick={() => onGraph(selected)}>
                <Network className="mr-2 size-4" />{tr("Kennisgraaf bekijken")}{" "}</Button>
              <Button
                disabled={!documents.some((d) => d.status === 'processed') || busy}
                onClick={() => onQuery(selected.id)}
              >
                <MessageSquare className="mr-2 size-4" />{tr("Stel een vraag")}{" "}</Button>
            </div>
          </div>
          {selected.can_write && (
            <section
              className="mt-7 rounded-2xl border bg-slate-50/60 p-5 dark:bg-slate-900/40"
              onDragOver={(event) => event.preventDefault()}
              onDrop={(event) => {
                event.preventDefault()
                if (!uploadBlocked) void upload(event.dataTransfer.files)
              }}
            >
              <h2 className="text-sm font-semibold">{tr("Kennis toevoegen")}</h2>
              <p className="text-muted-foreground mt-1 text-xs leading-5">{tr("Sleep bestanden hierheen of kies een bestand of map. Maximaal 50 MB per bestand.")}{" "}</p>
              <UploadModeSelector mode={mode} onChange={setMode} capabilities={capabilities} disabled={busy} />
              <div className="mt-4 flex flex-wrap gap-3">
                <Button
                  variant="outline"
                  className="bg-background"
                  disabled={uploadBlocked}
                  onClick={() => fileInput.current?.click()}
                >
                  <Upload className="mr-2 size-4" />{tr("Bestand kiezen")}{" "}</Button>
                <Button
                  variant="outline"
                  className="bg-background"
                  disabled={uploadBlocked}
                  onClick={() => folderInput.current?.click()}
                >
                  <FolderUp className="mr-2 size-4" />{tr("Map kiezen")}{" "}</Button>
              </div>
              <details className="text-muted-foreground mt-3 text-xs">
                <summary className="w-fit cursor-pointer rounded focus-visible:outline-2 focus-visible:outline-sky-700">{tr("Bestandstypen en importopties")}</summary>
                <p className="mt-2 leading-5">{tr("PDF, Word, tekst, Markdown en CSV/TSV. Mappen worden inclusief submappen verwerkt; dubbele bestanden tellen één keer. Maximaal 500 bestanden en 500 MB per upload.")}</p>
                <button className="mt-2 text-sky-800 underline underline-offset-4 disabled:opacity-50" disabled={uploadBlocked} onClick={() => void openServerFolder()}>{tr("Servermap importeren")}</button>
              </details>
              <input
                ref={fileInput}
                type="file"
                multiple
                className="hidden"
                aria-label={tr("Bestand uploaden")}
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
                aria-label={tr("Map uploaden")}
                onChange={(e) => void upload(e.target.files)}
              />
              {uploadCount > 0 && (
                <div className="mt-4 flex flex-wrap items-center gap-3 text-sm">
                  <p role="status" className="flex items-center gap-2">
                    <LoaderCircle className="size-4 animate-spin" />
                    {tr('{{count}} bestand(en) overdragen naar {{destination}}. De gekozen verwerking staat daarna klaar.', { count: uploadCount, destination: uploadDestination })}
                  </p>
                  <Button variant="outline" size="sm" onClick={() => uploadRequest.current?.abort()}>{tr("Overdracht afbreken")}{" "}</Button>
                </div>
              )}
            </section>
          )}
          {results.length > 0 && (
            <details className="mt-4 rounded-lg border px-4 py-3 text-xs">
              <summary className="cursor-pointer font-medium">
                {results.filter((r) => r.status === 'pending').length}{" "}{tr("toegevoegd ·")}{' '}
                {results.filter((r) => r.status === 'duplicate').length}{" "}{tr("al aanwezig ·")}{' '}
                {results.filter((r) => r.status === 'skipped').length}{" "}{tr("overgeslagen")}{" "}</summary>
              <ul className="mt-3 max-h-44 space-y-2 overflow-auto">
                {results.map((r, i) => (
                  <li key={i}>
                    {r.filename} —{' '}
                    {(r.reason && translateApiMessage(r.reason)) ||
                      (r.status === 'duplicate'
                        ? tr("Al aanwezig")
                        : r.status === 'pending'
                          ? tr("In wachtrij")
                          : r.status)}
                  </li>
                ))}
              </ul>
            </details>
          )}
          {pending > 0 && (
            <div role="status" className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-xl bg-sky-50 px-4 py-3 text-sm text-sky-900">
              <p>{pending}{" "}{tr("bestand(en) in verwerking. Je kunt ondertussen verder werken.")}</p>
              <button className="font-medium underline underline-offset-4" onClick={onProcessing}>{tr("Verwerking bekijken")}</button>
            </div>
          )}
          <div className="relative mt-7">
            <Search className="text-muted-foreground absolute top-3 left-3 size-4" />
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              aria-label={tr("Zoeken in documenten")}
              placeholder={tr("Zoek op titel, bestandsnaam of map")}
              className={`${inputClass} pl-10`}
            />
          </div>
          <div className="mt-4 overflow-hidden rounded-xl border">
            {visible.map((doc) => {
              const job = jobs.find((j) => j.document_id === doc.id)
              const waiting = job && isWaiting(job)
              return (
                <div key={doc.id} className="flex items-start gap-3 border-b p-4 last:border-b-0">
                  <BookOpen className="mt-1 size-4 shrink-0 text-sky-800" />
                  <div className="min-w-0 flex-1">
                    <p className="text-sm font-medium break-words">{doc.title}</p>
                    {job && <IngestionProgress job={job} title={doc.title} />}
                    <details className="text-muted-foreground mt-1 text-xs">
                      <summary className="w-fit cursor-pointer rounded focus-visible:outline-2 focus-visible:outline-sky-700">{tr("Bestandsdetails")}</summary>
                      <p className="mt-1 break-words">{doc.folder ? doc.folder + '/' : ''}{doc.filename}</p>
                    </details>
                    {job?.error && (
                      <p className="mt-2 text-xs leading-5 text-red-800">{translateApiMessage(job.error)}</p>
                    )}
                  </div>
                  <div className="max-w-[40%] text-right">
                    <span
                      className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[11px] ${doc.status === 'processed' ? 'bg-emerald-50 text-emerald-800' : doc.status === 'failed' ? 'bg-red-50 text-red-800' : waiting ? 'bg-amber-50 text-amber-900' : 'bg-sky-50 text-sky-800'}`}
                    >
                      {waiting ? <Clock3 aria-hidden="true" className="size-3 shrink-0" /> : doc.status === 'processing' && (
                        <LoaderCircle className="size-3 shrink-0 animate-spin" />
                      )}
                      {ingestionLabel(doc.status, job?.wait_reason)}
                    </span>
                    {job?.status === 'failed' && selected.can_write && (
                      <button
                        className="mt-2 block w-full text-xs text-sky-800 underline"
                        disabled={busy}
                        onClick={() => {
                          const request = requestScope.capture(selected.id)
                          setBusy(true)
                          setError('')
                          void api(collectionPath(selected.id, `/jobs/${job.id}/retry`), {
                            method: 'POST',
                            body: '{}'
                          })
                            .then(load)
                            .catch((e) => {
                              if (requestScope.accepts(request)) setError(message(e))
                              else onBackgroundError(message(e))
                            })
                            .finally(() => setBusy(false))
                        }}
                      >{tr("Opnieuw proberen")}{" "}</button>
                    )}
                  </div>
                </div>
              )
            })}
            {!visible.length && (
              <p className="text-muted-foreground p-8 text-center text-sm">
                {documents.length
                  ? tr("Geen documenten gevonden.")
                  : tr("Deze collectie is nog leeg. Voeg een bestand of een map toe om te beginnen.")}
              </p>
            )}
          </div>
        </>
      ) : (
        <>
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <p className="text-xs font-semibold tracking-wider text-sky-800 uppercase">{tr("Bibliotheek")}{" "}</p>
              <h1 className="mt-2 text-3xl font-semibold tracking-tight">{tr("Mijn collecties")}</h1>
              <p className="text-muted-foreground mt-3 text-sm leading-6">{tr("Beheer je eigen documenten en bekijk de kennis die je organisatie deelt.")}{" "}</p>
            </div>
            <Button disabled={busy} onClick={() => setCreate(true)}>
              <Plus className="mr-2 size-4" />{tr("Nieuwe collectie")}{" "}</Button>
          </div>
          {(['organisation', 'personal'] as const).map((type) => (
            <section key={type} className="mt-9">
              <h2 className="mb-4 text-sm font-semibold">
                {type === 'organisation' ? tr("Kennis van de organisatie") : tr("Mijn eigen kennis")}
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
                        setResults([])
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
                            ? tr("Alleen jij hebt toegang tot deze collectie.")
                            : tr("Gedeeld binnen je organisatie."))}
                      </p>
                      <p className="text-muted-foreground mt-4 text-xs">
                        {c.document_count}{" "}{tr("publicaties")}{" "}{c.pending_count ? ` · ${c.pending_count} ${tr('in verwerking')}` : ''}
                      </p>
                    </button>
                  ))}
              </div>
              {!collections.some((c) => c.kind === type) && (
                <p className="text-muted-foreground rounded-xl border border-dashed p-6 text-sm">
                  {type === 'personal'
                    ? tr("Maak een persoonlijke collectie om je eigen bestanden toe te voegen.")
                    : tr("Er zijn nog geen organisatiecollecties beschikbaar.")}
                </p>
              )}
            </section>
          ))}
        </>
      )}
      {pollError && (
        <p role="status" className="mt-5 text-sm text-amber-800">{tr("De verbinding is tijdelijk onderbroken. De status wordt automatisch opnieuw opgehaald.")}{" "}</p>
      )}
      {error && (
        <p
          role="alert"
          className="mt-5 rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-800"
        >
          {translateApiMessage(error)}
        </p>
      )}
      {create && (
        <Modal
          title={tr("Nieuwe collectie")}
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
            <label htmlFor="collection-name" className="mb-2 block text-sm font-medium">{tr("Naam")}{" "}</label>
            <input
              id="collection-name"
              autoFocus
              required
              maxLength={160}
              className={inputClass}
              placeholder={tr("Bijvoorbeeld: mijn literatuuronderzoek")}
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
            {account.can_create_organisation && (
              <>
                <label htmlFor="collection-kind" className="mt-5 mb-2 block text-sm font-medium">{tr("Zichtbaarheid")}{" "}</label>
                <select
                  id="collection-kind"
                  className={inputClass}
                  value={kind}
                  onChange={(e) => setKind(e.target.value as typeof kind)}
                >
                  <option value="personal">{tr("Persoonlijk — alleen voor mij")}</option>
                  <option value="organisation">{tr("Organisatie — gedeeld met collega’s")}</option>
                </select>
              </>
            )}
            <p className="text-muted-foreground mt-3 text-xs leading-5">
              {kind === 'personal'
                ? tr("Je bestanden en gesprekken zijn alleen voor jou toegankelijk.")
                : tr("Deze collectie begint met beperkte toegang. Een administrator stelt bij Collectierechten in welke groepen de kennis mogen gebruiken.")}
            </p>
            {error && (
              <p role="alert" className="mt-3 text-sm text-red-800">
                {translateApiMessage(error)}
              </p>
            )}
            <Button type="submit" className="mt-6" disabled={busy || !name.trim()}>{tr("Collectie maken")}{" "}</Button>
          </form>
        </Modal>
      )}
      {serverFolder && (
        <Modal
          title={tr("Map vanaf de server importeren")}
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
              <label className="mb-2 block text-sm font-medium" htmlFor="server-location">{tr("Importlocatie")}{" "}</label>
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
              <label className="mt-5 mb-2 block text-sm font-medium" htmlFor="folder-path">{tr("Map of mappad binnen deze locatie")}{" "}</label>
              <input
                id="folder-path"
                className={inputClass}
                value={folderPath}
                onChange={(e) => setFolderPath(e.target.value)}
                placeholder={tr("Leeg laten voor de hele locatie")}
              />
              <p className="text-muted-foreground mt-3 text-xs leading-5">{tr("Alle ondersteunde documenten in deze map en de submappen worden toegevoegd.")}{" "}</p>
              <UploadModeSelector mode={mode} onChange={setMode} capabilities={capabilities} disabled={busy} />
              {error && (
                <p className="mt-3 text-sm text-red-800" role="alert">
                  {translateApiMessage(error)}
                </p>
              )}
              <Button type="submit" className="mt-6" disabled={uploadBlocked}>{tr("Map importeren")}{" "}</Button>
            </form>
          ) : (
            <p className="text-muted-foreground text-sm leading-6">{tr("Er zijn nog geen servermappen voor jouw account beschikbaar. Je kunt met ‘Map kiezen’ wel een map op je eigen computer uploaden. Een beheerder kan een serverlocatie aan je account toewijzen.")}{" "}</p>
          )}
        </Modal>
      )}
    </div>
  )
}

export default function CollectionsApp() {
  useTranslation('collections')
  const [account, setAccount] = useState<Account | null>(null),
    [collections, setCollections] = useState<Collection[]>([]),
    [chats, setChats] = useState<CollectionChat[]>([]),
    [chat, setChat] = useState<CollectionChat | null>(null)
  const [view, setView] = useState<'new' | 'library' | 'chat' | 'admin' | 'graph' | 'ingestion'>('new'),
    [loading, setLoading] = useState(true),
    [busy, setBusy] = useState(false),
    [saving, setSaving] = useState(false),
    [error, setError] = useState(''),
    [settings, setSettings] = useState(false),
    [firstRun, setFirstRun] = useState(false),
    [sidebar, setSidebar] = useState(false),
    [saveError, setSaveError] = useState('')
  const [graphCollection, setGraphCollection] = useState<Collection | null>(null)
  const [pickerCollection, setPickerCollection] = useState('')
  const [transferCount, setTransferCount] = useState(0)
  const [importError, setImportError] = useState('')
  const [readyCollection, setReadyCollection] = useState<IngestionCollection | null>(null)
  const [libraryRequest, setLibraryRequest] = useState<{ id: string; sequence: number } | null>(null)
  const [retrying, setRetrying] = useState('')
  const ingestionWatch = useRef<IngestionWatch>({})
  const chatRef = useRef<CollectionChat | null>(null),
    pending = useRef<Record<string, unknown> | null>(null)
  const blocked = busy || saving || !!saveError
  const ingestion = useIngestionMonitor(Boolean(account), (status) => {
    setCollections(status.collections)
    const progress = advanceIngestionWatch(ingestionWatch.current, status)
    ingestionWatch.current = progress.watching
    setPickerCollection((selected) => collectionAfterIngestion(selected, progress.ready, status.collections))
    setReadyCollection((current) => progress.ready.at(-1) || (current ? status.collections.find((item) => item.id === current.id) || null : null))
  })
  const totals = ingestionTotals(ingestion.status?.collections || [])
  const pendingCount = totals.queued + totals.running + totals.waiting
  const queued = (id: string) => {
    const collection = ingestion.status?.collections.find((item) => item.id === id)
    if (!ingestionWatch.current[id]) ingestionWatch.current[id] = {
      ready: collection?.document_count || 0,
      failed: collection?.failed_count || 0
    }
    setPickerCollection((current) => current || id)
    void ingestion.refresh()
  }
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
        setError(tr("De toegang tot de collectie van dit gesprek is gewijzigd."))
      }
    } catch (e) {
      if (e instanceof ApiError && [401, 403].includes(e.status)) {
        setAccount(null)
        setCollections([])
        setChats([])
        setChat(null)
        setGraphCollection(null)
        setReadyCollection(null)
        setPickerCollection('')
        setTransferCount(0)
        setImportError('')
        ingestionWatch.current = {}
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
      setError(tr("Deze collectie is niet meer beschikbaar."))
    }
  }, [collections, graphCollection])
  useEffect(() => {
    let cancelled = false
    Promise.all([
      api<Account>('/api/me'),
      api<{ collections: Collection[] }>('/api/collections'),
      api<{ chats: CollectionChat[] }>('/api/chats'),
      api<ProviderStatus>('/api/settings')
    ])
      .then(([user, cs, hs, providerStatus]) => {
        if (!cancelled) {
          setAccount(user)
          setCollections(cs.collections)
          setChats(hs.chats)
          if (providerStatus.setup_required) {
            setFirstRun(true)
            setSettings(true)
          }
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
      if (busy || saving || pending.current || transferCount > 0) {
        e.preventDefault()
        e.returnValue = ''
      }
    }
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [busy, saving, transferCount])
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
    if (!current) throw new Error(tr("Open eerst een gesprek."))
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
  const navigate = (next: 'new' | 'library' | 'admin' | 'ingestion') => {
    if (blocked) return
    setView(next)
    setSidebar(false)
    setError('')
    void refresh().catch((e) => setError(message(e)))
  }
  const showCollection = (id: string) => {
    if (blocked) return
    setLibraryRequest((current) => ({ id, sequence: (current?.sequence || 0) + 1 }))
    navigate('library')
  }
  const retryJob = async (collection: string, job: string) => {
    setRetrying(job)
    setImportError('')
    try {
      await api(collectionPath(collection, `/jobs/${job}/retry`), { method: 'POST', body: '{}' })
      queued(collection)
      await ingestion.refresh()
    } catch (e) { setImportError(message(e)) }
    finally { setRetrying('') }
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
            aria-label={tr("Navigatie openen")}
            onClick={() => setSidebar((v) => !v)}
          >
            <Menu className="size-5" />
          </Button>
          <img src="/webui/scp-logo.svg" alt="SCP" className="h-10 w-auto" />
          <span className="border-l pl-3 text-xl font-bold tracking-[.12em] text-sky-900 dark:text-sky-200">
            BRON
          </span>
          <span className="text-muted-foreground hidden text-xs sm:block">{tr("Kennis verkennen")}</span>
          <div className="ml-auto flex items-center gap-2">
            <span className="text-muted-foreground hidden max-w-[30vw] truncate text-xs sm:block">
              {account?.email}
            </span>
            {account?.development && (
              <span className="hidden rounded-full bg-amber-50 px-2 py-1 text-[10px] text-amber-800 lg:block">{tr("Lokaal op deze computer")}{" "}</span>
            )}
            <LanguageSelector />
            <Button
              variant="ghost"
              size="icon"
              aria-label={tr("Mijn instellingen")}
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
              aria-label={tr("Navigatie sluiten")}
              className="absolute inset-0 z-30 bg-slate-950/25 md:hidden"
              onClick={() => setSidebar(false)}
            />
          )}
          <aside
            className={`${sidebar ? 'flex' : 'hidden'} absolute inset-y-0 left-0 z-40 w-64 shrink-0 flex-col border-r bg-slate-50 md:static md:flex dark:bg-slate-950`}
            aria-label={tr("Navigatie")}
          >
            <div className="space-y-1 p-3 pt-5">
              <Button
                className="w-full justify-start gap-2"
                disabled={blocked || !account}
                onClick={() => navigate('new')}
              >
                <Plus className="size-4" />{tr("Nieuw gesprek")}{" "}</Button>
              <button
                disabled={blocked || !account}
                onClick={() => navigate('library')}
                className={`mt-2 flex w-full items-center gap-2 rounded-lg px-3 py-3 text-sm disabled:opacity-50 ${view === 'library' ? 'bg-sky-100 font-medium text-sky-950' : 'text-slate-600 hover:bg-slate-100'}`}
              >
                <Library className="size-4" />{tr("Collecties")}{" "}</button>
              <button
                disabled={blocked || !account}
                onClick={() => navigate('ingestion')}
                className={`flex w-full items-center gap-2 rounded-lg px-3 py-3 text-sm disabled:opacity-50 ${view === 'ingestion' ? 'bg-sky-100 font-medium text-sky-950' : 'text-slate-600 hover:bg-slate-100'}`}
              >
                <ListChecks className="size-4" />{tr("Verwerking")}{" "}{(pendingCount + transferCount > 0 || totals.failed > 0 || ingestion.error) && (
                  <span className={`ml-auto rounded-full px-2 py-0.5 text-xs ${totals.failed || ingestion.error ? 'bg-amber-100 text-amber-900' : 'bg-sky-100 text-sky-900'}`} aria-label={ingestion.error ? tr("Status niet beschikbaar") : tr('{{active}} in verwerking, {{failed}} mislukt, {{transfers}} in overdracht', { active: pendingCount, failed: totals.failed, transfers: transferCount })}>
                    {ingestion.error ? '!' : pendingCount + transferCount || totals.failed}
                  </span>
                )}
              </button>
              {account?.is_admin && (
                <button
                  disabled={blocked}
                  onClick={() => navigate('admin')}
                  className={`flex w-full items-center gap-2 rounded-lg px-3 py-3 text-sm disabled:opacity-50 ${view === 'admin' ? 'bg-sky-100 font-medium text-sky-950' : 'text-slate-600 hover:bg-slate-100'}`}
                >
                  <ShieldCheck className="size-4" />{tr("Beheer")}{" "}</button>
              )}
            </div>
            <p className="text-muted-foreground px-5 pt-3 pb-2 text-[11px] font-semibold tracking-wider uppercase">{tr("Mijn gesprekken")}{" "}</p>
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
                    <span className="block truncate text-sm">{item.title === 'Nieuw gesprek' ? tr('Nieuw gesprek') : item.title}</span>
                    <span className="mt-1 block truncate text-[10px] opacity-65">
                      {collections.find((c) => c.id === item.collection_id)?.name || tr("Collectie")}
                    </span>
                  </span>
                </button>
              ))}
              {!chats.length && !loading && (
                <p className="text-muted-foreground px-3 py-3 text-xs leading-5">{tr("Je gesprekken verschijnen hier. Elk gesprek blijft gekoppeld aan zijn collectie.")}{" "}</p>
              )}
            </nav>
            <div className="border-t p-3">
              <button
                className="text-muted-foreground flex w-full items-center gap-2 rounded-lg px-3 py-2 text-xs hover:bg-slate-100"
                onClick={() => setSettings(true)}
                disabled={!account}
              >
                <Settings2 className="size-4" />{tr("Instellingen en verbruik")}{" "}</button>
              {!account?.development && (
                <a
                  href="/api/logout"
                  className="text-muted-foreground mt-1 flex items-center gap-2 px-3 py-2 text-xs"
                >
                  <LogOut className="size-4" />{tr("Uitloggen")}{" "}</a>
              )}
            </div>
          </aside>
          <section className="flex min-w-0 flex-1 flex-col">
            {error && (
              <div role="alert" className="m-4 rounded-lg bg-red-50 p-3 text-sm text-red-800">
                {translateApiMessage(error)}
              </div>
            )}
            {importError && (
              <div role="alert" className="mx-4 mt-3 rounded-lg bg-red-50 p-3 text-sm text-red-800">
                <p>{translateApiMessage(importError)}</p>
                <button disabled={blocked} className="mt-1 underline" onClick={() => navigate('library')}>{tr("Naar bestanden")}</button>
                <button className="mt-1 ml-4 underline" onClick={() => setImportError('')}>{tr("Sluiten")}</button>
              </div>
            )}
            {transferCount > 0 && view !== 'library' && view !== 'ingestion' && (
              <div role="status" className="mx-4 mt-3 flex flex-wrap items-center gap-2 rounded-lg bg-sky-50 p-3 text-sm text-sky-900">
                <LoaderCircle className="size-4 animate-spin" />
                <span>{transferCount}{" "}{tr("bestand(en) overdragen. Houd dit browservenster open.")}</span>
                <button disabled={blocked} className="underline" onClick={() => navigate('library')}>{tr("Bekijken of afbreken")}</button>
              </div>
            )}
            {ingestion.error && view !== 'ingestion' && (
              <div role="status" className="mx-4 mt-3 rounded-lg bg-amber-50 p-3 text-sm text-amber-950">
                {translateApiMessage(ingestion.error)} <button disabled={blocked} className="underline" onClick={() => navigate('ingestion')}>{tr("Verwerking openen")}</button>
              </div>
            )}
            {readyCollection && ingestion.status?.collections.some((item) => item.id === readyCollection.id) && (
              <div role="status" className="mx-4 mt-3 flex flex-wrap items-center justify-between gap-3 rounded-lg bg-emerald-50 p-3 text-sm text-emerald-950">
                <p><strong>{readyCollection.name}</strong>: {readyCollection.document_count}{" "}{tr("beschikbaar")}{readyCollection.failed_count ? ` · ${readyCollection.failed_count} ${tr('mislukt')}` : ''}.</p>
                <div className="flex gap-3">
                  <button disabled={blocked} className="font-medium underline" onClick={() => { setReadyCollection(null); void start(readyCollection.id) }}>{tr("Stel een vraag")}</button>
                  {readyCollection.failed_count > 0 && <button disabled={blocked} className="underline" onClick={() => navigate('ingestion')}>{tr("Fouten bekijken")}</button>}
                  <button className="underline" onClick={() => setReadyCollection(null)}>{tr("Sluiten")}</button>
                </div>
              </div>
            )}
            {saveError && (
              <div role="alert" className="m-3 rounded-lg bg-amber-50 p-3 text-xs text-amber-950">
                <p>{translateApiMessage(saveError)}{" "}{tr("Je wijzigingen blijven in dit venster.")}</p>
                <div className="mt-2 flex gap-4">
                  <button
                    className="underline"
                    disabled={saving}
                    onClick={() => {
                      if (pending.current) void save(pending.current).catch(() => {})
                    }}
                  >{tr("Opslaan opnieuw proberen")}{" "}</button>
                  <button
                    className="underline"
                    disabled={saving || busy}
                    onClick={() => {
                      if (
                        chat &&
                        window.confirm(
                          tr("De opgeslagen versie laden? Niet-opgeslagen wijzigingen vervallen.")
                        )
                      )
                        void api<CollectionChat>('/api/chats/' + chat.id)
                          .then(open)
                          .catch((e) => setError(message(e)))
                    }}
                  >{tr("Opgeslagen versie laden")}{" "}</button>
                </div>
              </div>
            )}
            {loading ? (
              <div className="text-muted-foreground flex flex-1 items-center justify-center gap-2 text-sm">
                <LoaderCircle className="size-4 animate-spin" />{tr("Je omgeving laden…")}{" "}</div>
            ) : view === 'new' ? (
              <div className="min-h-0 flex-1 overflow-auto">
                <CollectionPicker
                  collections={collections}
                  busy={blocked}
                  selected={pickerCollection}
                  onSelect={setPickerCollection}
                  onOpen={(id) => void start(id)}
                  onManage={() => navigate('library')}
                />
              </div>
            ) : view === 'ingestion' ? (
              <div className="min-h-0 flex-1 overflow-auto">
                <IngestionOverview
                  status={ingestion.status}
                  error={translateApiMessage(ingestion.error)}
                  transferCount={transferCount}
                  blocked={blocked}
                  retrying={retrying}
                  onRetry={(collection, job) => void retryJob(collection, job)}
                  onRefresh={() => void ingestion.refresh()}
                  onCollection={showCollection}
                  onQuery={(id) => void start(id)}
                />
              </div>
            ) : view === 'admin' && account?.is_admin ? (
              <div className="min-h-0 flex-1 overflow-auto">
                <Suspense fallback={<ScreenLoading />}><Administration onChanged={refresh} /></Suspense>
              </div>
            ) : view === 'graph' && graphCollection ? (
              <div className="min-h-0 flex-1 overflow-auto">
                <Suspense fallback={<ScreenLoading />}><CollectionGraph
                  key={graphCollection.id}
                  collection={graphCollection}
                  onBack={() => navigate('library')}
                /></Suspense>
              </div>
            ) : view === 'library' ? null : chat ? (
              <>
                <div className="flex items-center gap-2 border-b px-5 py-2.5">
                  <span className="min-w-0 flex-1 truncate text-sm font-medium">{chat.title === 'Nieuw gesprek' ? tr('Nieuw gesprek') : chat.title}</span>
                  <span
                    role="status"
                    className="text-muted-foreground flex items-center gap-1 text-[11px]"
                  >
                    {saving ? (
                      <>
                        <LoaderCircle className="size-3 animate-spin" />{tr("Opslaan…")}{" "}</>
                    ) : (
                      <>
                        <Check className="size-3" />{tr("Opgeslagen")}{" "}</>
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
                      collectionName: active?.name || tr("Collectie"),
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
            {account && (
              <div hidden={view !== 'library' || loading} className="min-h-0 flex-1 overflow-auto">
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
                  onProcessing={() => navigate('ingestion')}
                  onQueued={queued}
                  onTransferChange={setTransferCount}
                  onBackgroundError={setImportError}
                  settingsOpen={settings}
                  openRequest={libraryRequest}
                />
              </div>
            )}
          </section>
        </div>
        {settings && <Suspense fallback={<ScreenLoading />}><ProviderSettings firstRun={firstRun} onClose={() => { setSettings(false); setFirstRun(false) }} /></Suspense>}
      </main>
    </ThemeProvider>
  )
}

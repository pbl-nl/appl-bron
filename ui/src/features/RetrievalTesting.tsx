import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { ArrowDown, ArrowUp, Plus, Settings2, X } from 'lucide-react'
import Button from '@/components/ui/Button'
import Textarea from '@/components/ui/Textarea'
import {
  ContextInfo,
  ContextUsage,
  Publication,
  PublicationCatalogue,
  QueryMetadata,
  QueryRequest,
  estimateContext,
  getContextInfo,
  getPublicationCatalogue,
  queryText,
  queryTextStream
} from '@/api/lightrag'
import { useSettingsStore } from '@/stores/settings'
import { useBackendState } from '@/stores/state'
import { ChatMessage, MessageWithError, OpenSource } from '@/components/retrieval/ChatMessage'
import QuerySettings from '@/components/retrieval/QuerySettings'
import SCPWelcome from '@/components/retrieval/SCPWelcome'
import PublicationFilter from '@/components/retrieval/PublicationFilter'
import ContextMeter from '@/components/retrieval/ContextMeter'
import SourcePanel, { ActiveSource } from '@/components/retrieval/SourcePanel'
import {
  buildConversationHistory,
  documentScopeChanged,
  selectedDocumentIds,
  serializeDocumentSelection,
  sourcePanelUrl
} from '@/components/retrieval/conversation'
import { errorMessage } from '@/lib/utils'
import { inputSecurityError } from '@/lib/inputSecurity'
import { pilotDefaults } from '@/pilotDefaults'

const id = () => crypto.randomUUID()

export type PersonalChatSession = {
  collectionId?: string
  collectionName?: string
  chatId?: string
  initialMessages: MessageWithError[]
  documentIds: number[] | null
  blocked: boolean
  chatEnabled: boolean
  limits?: { max_query_chars?: number; max_history_messages?: number; max_history_chars?: number }
  saveMessages: (messages: MessageWithError[]) => Promise<void>
  changeSelection: (ids: number[] | null) => Promise<void>
  onBusyChange: (busy: boolean) => void
  onNew: () => void
}

const demoQuerySettings: Omit<QueryRequest, 'query'> = {
  ...pilotDefaults, mode: 'mix', stream: true,
  only_need_context: false, only_need_prompt: false, include_references: true
}

export default function RetrievalTesting({ session }: { session?: PersonalChatSession }) {
  const localQuerySettings = useSettingsStore.use.querySettings()
  const localCurrentTab = useSettingsStore.use.currentTab()
  const querySettings = session?.collectionId ? localQuerySettings : session ? demoQuerySettings : localQuerySettings
  const currentTab = session ? 'retrieval' : localCurrentTab
  const lastHealthCheck = useBackendState.use.lastCheckTime()
  const [messages, setMessages] = useState<MessageWithError[]>(() =>
    (session ? session.initialMessages : useSettingsStore.getState().retrievalHistory)
      .map((message) => ({ ...message, id: ('id' in message && typeof message.id === 'string') ? message.id : id(), isThinking: false }))
  )
  const [inputValue, setInputValue] = useState('')
  const [isLoading, setIsLoading] = useState(false)
  const [inputError, setInputError] = useState('')
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [publications, setPublications] = useState<Publication[]>([])
  const [catalogueCounts, setCatalogueCounts] = useState<PublicationCatalogue['counts']>()
  const [publicationError, setPublicationError] = useState('')
  const [source, setSource] = useState<ActiveSource | null>(null)
  const [contextInfo, setContextInfo] = useState<ContextInfo | null>(null)
  const [contextUsage, setContextUsage] = useState<ContextUsage | null>(
    () =>
      [...(session ? session.initialMessages : useSettingsStore.getState().retrievalHistory)]
        .reverse()
        .find((message) => message.context_usage)?.context_usage || null
  )
  const [contextPending, setContextPending] = useState(false)
  const [contextUnavailable, setContextUnavailable] = useState(false)
  const [contextDraft, setContextDraft] = useState(false)
  const [following, setFollowing] = useState(true)
  const followRef = useRef(true)
  const messagesRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLTextAreaElement>(null)
  const loadingRef = useRef(false)
  const queryAbort = useRef<AbortController | null>(null)
  const mountedRef = useRef(true)
  const selection = session ? session.documentIds : querySettings.document_ids ?? null
  const available = useMemo(
    () => publications.map((publication, index) => publication.document_id ?? index + 1),
    [publications]
  )
  const selected = selectedDocumentIds(selection, available)
  const history = useMemo(() => buildConversationHistory(messages), [messages])
  const previousScope = [...messages]
    .reverse()
    .find((message) => message.role === 'assistant')?.document_ids
  const scopeChanged =
    messages.length > 0 && documentScopeChanged(previousScope, selection, available)
  const canAsk = !isLoading && !session?.blocked && session?.chatEnabled !== false && publications.length > 0 && selected.length > 0 && !publicationError
  const unansweredQuestion = messages.at(-1)?.role === 'user' ? messages.at(-1) : undefined

  useEffect(() => {
    mountedRef.current = true
    getContextInfo()
      .then((info) => {
        if (mountedRef.current) setContextInfo(info)
      })
      .catch(() => {})
    return () => {
      mountedRef.current = false
      queryAbort.current?.abort()
    }
  }, [])

  // Refresh when returning from uploads, after health updates, and on window focus.
  // "All" remains dynamic; an explicit subset never silently admits a new report.
  useEffect(() => {
    if (currentTab !== 'retrieval') return
    let cancelled = false
    let sequence = 0
    const refresh = async () => {
      const requestSequence = ++sequence
      try {
        const data = await getPublicationCatalogue(session?.collectionId)
        if (cancelled || requestSequence !== sequence) return
        setPublications(data.publications.filter(publication => publication.queryable !== false))
        setCatalogueCounts(data.counts)
        setPublicationError('')
      } catch {
        if (!cancelled && requestSequence === sequence)
          setPublicationError('De publicatielijst kon niet worden vernieuwd. Er wordt automatisch opnieuw geprobeerd.')
      }
    }
    void refresh()
    window.addEventListener('focus', refresh)
    return () => { cancelled = true; window.removeEventListener('focus', refresh) }
  }, [currentTab, lastHealthCheck])

  useEffect(() => {
    if (isLoading) {
      setContextPending(false)
      return
    }
    const latest = [...messages].reverse().find((message) => message.context_usage)?.context_usage
    if (!inputValue.trim() && latest && !scopeChanged) {
      setContextPending(false)
      setContextUsage(latest)
      setContextDraft(false)
      setContextUnavailable(false)
      return
    }
    if (!available.length) {
      setContextPending(false)
      return
    }
    const controller = new AbortController()
    setContextPending(true)
    const timeout = window.setTimeout(() => {
      estimateContext(
        {
          ...querySettings,
          collection_id: session?.collectionId,
          mode: 'mix',
          query: inputValue.trim(),
          conversation_history: history,
          document_ids: serializeDocumentSelection(selection, available)
        },
        controller.signal
      )
        .then((usage) => {
          if (!controller.signal.aborted) {
            setContextUsage(usage)
            setContextDraft(true)
            setContextUnavailable(false)
          }
        })
        .catch(() => {
          if (!controller.signal.aborted) setContextUnavailable(true)
        })
        .finally(() => {
          if (!controller.signal.aborted) setContextPending(false)
        })
    }, 450)
    return () => {
      window.clearTimeout(timeout)
      controller.abort()
    }
  }, [inputValue, history, isLoading, querySettings, selection, available, messages, scopeChanged])

  useEffect(() => {
    if (followRef.current && messagesRef.current)
      messagesRef.current.scrollTop = messages.length ? messagesRef.current.scrollHeight : 0
  }, [messages])
  useEffect(() => {
    if (!inputRef.current) return
    inputRef.current.style.height = 'auto'
    inputRef.current.style.height = `${Math.min(inputRef.current.scrollHeight, 160)}px`
  }, [inputValue])

  const closeSource = useCallback(() => {
    setSource((current) => {
      window.requestAnimationFrame(() => current?.trigger?.focus())
      return null
    })
  }, [])
  const openSource: OpenSource = (href, title, trigger) => {
    const url = sourcePanelUrl(href, window.location.origin)
    if (url) setSource({ url, title: title || 'Bronpassage', trigger })
  }
  const fillQuestion = (question: string) => {
    setInputValue(question)
    setInputError('')
    inputRef.current?.focus()
  }
  const submit = async (resume = false) => {
    const query = resume ? unansweredQuestion?.content || '' : inputValue.trim()
    if (!query || loadingRef.current) return
    const submittedHistory = resume ? buildConversationHistory(messages.slice(0, -1)) : history
    const securityError = inputSecurityError({ ...querySettings, query, conversation_history: submittedHistory })
    if (securityError) {
      setInputError(securityError)
      return
    }
    if (session?.limits && (
      query.length > (session.limits.max_query_chars ?? Infinity) ||
      submittedHistory.length > (session.limits.max_history_messages ?? Infinity) ||
      submittedHistory.reduce((total, message) => total + message.content.length, 0) > (session.limits.max_history_chars ?? Infinity)
    )) {
      setInputError(query.length > (session.limits.max_query_chars ?? Infinity)
        ? `Maak je vraag korter (maximaal ${session.limits.max_query_chars} tekens).`
        : 'Dit gesprek heeft de grens van de demo bereikt. Begin een nieuw gesprek; de volledige geschiedenis blijft opgeslagen.')
      return
    }
    if (!canAsk) {
      setInputError(
        publicationError || 'Selecteer minstens één publicatie om een vraag te stellen.'
      )
      return
    }
    loadingRef.current = true
    session?.onBusyChange(true)
    const documentIds = serializeDocumentSelection(selection, available)
    const corpusVersion = [...messages]
      .reverse()
      .find((message) => message.corpus_version)?.corpus_version
    const user: MessageWithError = resume && unansweredQuestion ? { ...unansweredQuestion, document_ids: documentIds } : {
      id: id(),
      role: 'user',
      content: query,
      document_ids: documentIds,
      corpus_version: corpusVersion
    }
    let assistant: MessageWithError = {
      id: id(),
      role: 'assistant',
      content: '',
      isThinking: true,
      document_ids: documentIds,
      progress: { stage: 'prepare', label: 'Vraag voorbereiden…' }
    }
    const prior = resume ? [...messages.slice(0, -1), user] : [...messages, user]
    const requestHistory = submittedHistory
    const update = (patch: Partial<MessageWithError>) => {
      assistant = { ...assistant, ...patch }
      if (mountedRef.current) setMessages([...prior, assistant])
    }
    followRef.current = true
    setFollowing(true)
    setMessages([...prior, assistant])
    setInputValue('')
    setInputError('')
    setIsLoading(true)
    setContextDraft(false)
    setContextPending(false)
    const request: QueryRequest = {
      ...querySettings,
      collection_id: session?.collectionId,
      chat_id: session?.chatId,
      retrieval_strategy: querySettings.retrieval_strategy === 'legacy' && session?.collectionId ? 'reranked' : querySettings.retrieval_strategy,
      query,
      mode: 'mix',
      conversation_history: requestHistory,
      document_ids: documentIds,
      only_need_context: false,
      only_need_prompt: false,
      include_references: true
    }
    const metadata = (data: QueryMetadata) => {
      update(data)
      if (data.context_usage) {
        setContextUsage(data.context_usage)
        setContextUnavailable(false)
      }
    }
    let questionSaved = !session
    try {
      if (session) {
        update({ progress: { stage: 'save', label: 'Vraag veilig opslaan…' } })
        await session.saveMessages(prior)
        questionSaved = true
        update({ progress: { stage: 'prepare', label: 'Vraag voorbereiden…' } })
      }
      if (querySettings.stream !== false) {
        queryAbort.current = new AbortController()
        await queryTextStream(
          request,
          (chunk) => update({ content: assistant.content + chunk }),
          (error) =>
            update({
              content: assistant.content
                ? `${assistant.content}\n\nHet antwoord kon niet worden voltooid: ${error}`
                : error,
              isError: true
            }),
          (pathrag) => update({ pathrag }),
          (media) => update({ media }),
          (source_coverage) => update({ source_coverage }),
          (progress) => update({ progress }),
          metadata,
          queryAbort.current.signal
        )
      } else {
        update({ progress: { stage: 'request', label: 'Bronnen zoeken en antwoord opstellen…' } })
        const { response, ...data } = await queryText(request)
        metadata(data)
        update({ content: response })
      }
      if (!assistant.content.trim() && !assistant.isError)
        update({
          content: 'Er is geen antwoord ontvangen. Probeer je vraag opnieuw.',
          isError: true
        })
    } catch (error) {
      if (questionSaved) update({ content: errorMessage(error), isError: true })
      else {
        if (mountedRef.current) setMessages(prior)
        setInputError('Je vraag is nog niet aan het model verstuurd. Rond eerst het opslaan af.')
      }
    } finally {
      if (questionSaved) {
        update({ isThinking: false })
        if (session) {
          try { await session.saveMessages([...prior, assistant]) } catch { /* The account UI retains the draft and exposes retry. */ }
        } else useSettingsStore.getState().setRetrievalHistory([...prior, assistant])
      }
      loadingRef.current = false
      queryAbort.current = null
      session?.onBusyChange(false)
      if (mountedRef.current) {
        setIsLoading(false)
        inputRef.current?.focus()
      }
    }
  }
  const clearConversation = () => {
    if (isLoading) return
    if (session) { session.onNew(); return }
    setMessages([])
    useSettingsStore.getState().setRetrievalHistory([])
    setContextUsage(null)
    setContextUnavailable(false)
    setInputError('')
    closeSource()
    inputRef.current?.focus()
  }

  return (
    <div className="relative flex size-full gap-3 overflow-hidden px-3 pb-4 md:px-5">
      <div className="mx-auto flex max-w-5xl min-w-0 flex-1 flex-col">
        <header className="flex shrink-0 flex-wrap items-center justify-between gap-3 border-b border-slate-200/70 py-4 dark:border-slate-800">
          <div>
            <h1 className="text-lg font-semibold tracking-tight text-slate-900 dark:text-slate-100">
              {session?.collectionName || 'Publicatieverkenner'}
            </h1>
            <p className="text-muted-foreground mt-0.5 text-xs">
              {session?.collectionId ? 'Stel vragen over deze collectie. Verfijn je bronnen rechtsboven.' : 'SCP-onderzoek, met de bron binnen handbereik.'}
            </p>
          </div>
          <div className="flex items-center gap-2">
            <PublicationFilter
              publications={publications}
              selection={selection}
              disabled={isLoading || session?.blocked}
              error={publicationError}
              counts={catalogueCounts}
              onChange={(document_ids) => {
                if (session) {
                  void session.changeSelection(document_ids).catch(() => {})
                  setInputError('')
                  return
                }
                useSettingsStore.getState().updateQuerySettings({
                  document_ids,
                  ...(document_ids !== null && querySettings.retrieval_strategy === 'legacy'
                    ? { retrieval_strategy: 'reranked' }
                    : {})
                })
                setInputError('')
              }}
            />
            {(!session || session.collectionId) && <Button
              variant="ghost"
              size="icon"
              className="text-muted-foreground size-8"
              aria-label="Geavanceerde zoekinstellingen"
              onClick={() => setSettingsOpen(true)}
              disabled={isLoading}
            >
              <Settings2 className="size-4" />
            </Button>}
          </div>
        </header>
        {publicationError && (
          <p role="alert" className="mt-2 rounded-lg bg-red-50 p-3 text-xs text-red-800">
            {publicationError}
          </p>
        )}
        {scopeChanged && !isLoading && (
          <p className="text-muted-foreground shrink-0 px-1 pt-3 text-xs leading-5">
            Je bronselectie is gewijzigd. Volgende antwoorden gebruiken deze selectie; eerdere
            antwoorden houden hun oorspronkelijke bronnen.
          </p>
        )}
        <div className="relative min-h-0 flex-1">
          <div
            ref={messagesRef}
            onScroll={() => {
              const element = messagesRef.current
              if (!element) return
              const near = element.scrollHeight - element.scrollTop - element.clientHeight < 100
              followRef.current = near
              setFollowing(near)
            }}
            className="absolute inset-0 overflow-y-auto overscroll-contain [scrollbar-gutter:stable]"
          >
            {messages.length ? (
              <div className="mx-auto flex max-w-3xl flex-col gap-9 px-2 py-7 md:px-5">
                {messages.map((message, index) => (
                  <ChatMessage
                    key={message.id}
                    message={message}
                    onOpenSource={openSource}
                    onFollowup={(question) => {
                      const originalQuestion = messages
                        .slice(0, index)
                        .reverse()
                        .find((item) => item.role === 'user')?.content
                      fillQuestion(
                        originalQuestion
                          ? `Bij mijn eerdere vraag “${originalQuestion}”: ${question}`
                          : question
                      )
                    }}
                    busy={isLoading || session?.blocked}
                  />
                ))}
              </div>
            ) : (
              <SCPWelcome
                collectionName={session?.collectionName}
                onSelect={fillQuestion}
                selectedCount={selected.length}
                totalCount={publications.length}
              />
            )}
          </div>
          {!following && messages.length > 0 && (
            <Button
              variant="outline"
              size="icon"
              aria-label="Naar het laatste antwoord"
              className="bg-background absolute bottom-3 left-1/2 size-8 -translate-x-1/2 rounded-full shadow-sm"
              onClick={() => {
                followRef.current = true
                setFollowing(true)
                if (messagesRef.current)
                  messagesRef.current.scrollTop = messagesRef.current.scrollHeight
              }}
            >
              <ArrowDown className="size-4" />
            </Button>
          )}
        </div>
        <div className="mx-auto w-full max-w-3xl shrink-0 pt-2">
          {session && unansweredQuestion && !isLoading && <div className="mb-2 flex flex-wrap items-center justify-between gap-2 rounded-xl bg-sky-50 px-3 py-2 text-xs text-sky-950 dark:bg-sky-950 dark:text-sky-100"><span>Deze vraag heeft nog geen antwoord.</span><Button size="sm" variant="ghost" disabled={!canAsk} onClick={() => void submit(true)}>Vraag beantwoorden</Button></div>}
          <form
            onSubmit={(event) => {
              event.preventDefault()
              void submit()
            }}
            className="bg-background rounded-2xl border border-slate-200 p-3 shadow-[0_2px_16px_rgba(15,23,42,0.04)] focus-within:border-sky-400 dark:border-slate-700"
          >
            <label htmlFor="query-input" className="sr-only">
              Vraag over de geselecteerde publicaties
            </label>
            <Textarea
              ref={inputRef}
              id="query-input"
              value={inputValue}
              onChange={(event) => {
                setInputValue(event.target.value)
                setInputError('')
              }}
              rows={1}
              disabled={isLoading || session?.blocked || session?.chatEnabled === false}
              placeholder={
                selected.length || !publications.length
                  ? messages.length
                    ? 'Stel een vervolgvraag…'
                    : 'Wat wil je weten over de publicaties?'
                  : 'Selecteer eerst een publicatie…'
              }
              className="max-h-40 min-h-11 resize-none border-0 bg-transparent px-2 py-2 text-[15px] shadow-none focus-visible:ring-0"
              onKeyDown={(event) => {
                if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
                  event.preventDefault()
                  void submit()
                }
              }}
            />
            <div className="mt-1 flex items-center gap-2">
              <Button
                variant="ghost"
                size="sm"
                className="text-muted-foreground h-8 gap-1.5 rounded-full px-2.5 text-xs"
                disabled={isLoading || session?.blocked || !messages.length}
                onClick={clearConversation}
                type="button"
              >
                <Plus className="size-3.5" />
                Nieuw gesprek
              </Button>
              <div className="ml-auto">
                <ContextMeter
                  usage={contextUsage}
                  info={contextInfo}
                  pending={contextPending}
                  draft={contextDraft}
                  unavailable={contextUnavailable}
                />
              </div>
              <Button
                type="submit"
                size="icon"
                className="ml-1 size-9 shrink-0 rounded-full bg-sky-900 text-white hover:bg-sky-800"
                aria-label="Vraag versturen"
                disabled={!canAsk || !inputValue.trim()}
              >
                <ArrowUp className="size-4" />
              </Button>
            </div>
          </form>
          <div className="text-muted-foreground flex min-h-6 items-center justify-between gap-3 px-2 pt-1.5 text-[10px]">
            <span>
              {inputError ? (
                <span role="alert" className="text-red-700">
                  {inputError}
                </span>
              ) : (
                'AI kan fouten maken. Controleer belangrijke uitspraken in de bron.'
              )}
            </span>
            <span className="hidden shrink-0 sm:inline">
              Enter om te versturen · Shift+Enter voor een nieuwe regel
            </span>
          </div>
          {contextUsage?.history_truncated && (
            <p className="px-2 text-[11px] text-amber-800 dark:text-amber-300">
              De oudste gespreksbeurten passen niet meer in het contextvenster. Bekijk de
              contextmeter voor details.
            </p>
          )}
        </div>
      </div>
      {source && <SourcePanel source={source} onClose={closeSource} />}
      {settingsOpen && (
        <aside
          className="bg-background absolute inset-y-0 right-0 z-30 flex max-w-full flex-col rounded-l-xl border p-3 shadow-xl"
          aria-label="Zoekinstellingen"
        >
          <div className="mb-2 flex items-center justify-between gap-3">
            <span className="text-sm font-semibold">Geavanceerde instellingen</span>
            <Button
              variant="ghost"
              size="icon"
              aria-label="Instellingen sluiten"
              onClick={() => setSettingsOpen(false)}
            >
              <X className="size-4" />
            </Button>
          </div>
          <QuerySettings collectionMode={Boolean(session?.collectionId)} />
        </aside>
      )}
    </div>
  )
}

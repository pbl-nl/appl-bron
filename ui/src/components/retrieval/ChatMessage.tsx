import { localizeRetrievalMessage } from '@/lib/retrievalMessages'
import { useTranslation } from 'react-i18next'
import { ReactNode, useEffect, useRef, memo, useState, lazy, Suspense } from 'react'
import { Message, SourceReference, SourceCalculation } from '@/api/lightrag'
import useTheme from '@/hooks/useTheme'
import { cn } from '@/lib/utils'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import remarkMath from 'remark-math'
import { BookOpen, ChevronDown, Copy, Check, GitBranch, Microscope, Search, Calculator } from 'lucide-react'
import { answerText, sourcePanelUrl, splitAnswerSources } from './conversation'
import Button from '@/components/ui/Button'
import AnswerTable from './AnswerTable'
import AnswerProgress from './AnswerProgress'
import RequestUsageDetails from './RequestUsageDetails'

const SyntaxBlock = lazy(() => import('./SyntaxBlock'))

type KaTeXOptions = { throwOnError?: boolean; strict?: boolean; trust?: boolean }
export type MessageWithError = Message & {
  id: string
  isError?: boolean
  isThinking?: boolean
  mermaidRendered?: boolean
  latexRendered?: boolean
}
export type OpenSource = (href: string, title?: string, trigger?: HTMLElement) => void

function referenceUrl(reference: SourceReference) {
  return (
    reference.viewer_url ||
    (reference.evidence_id
      ? `/bron?bewijs=${encodeURIComponent(reference.evidence_id)}`
      : reference.url || reference.pdf_url || reference.file_path)
  )
}

function calculationValue(value: string) {
  // Preserve the exact decimal string, including integers larger than JS Number.
  const [integer, fraction] = value.split('.')
  return integer.replace(/\B(?=(\d{3})+(?!\d))/g, '.') + (fraction ? `,${fraction}` : '')
}

function calculationOperand(operand: SourceCalculation['operands'][number]) {
  try {
    const raw = operand.quote.trim()
    const row = JSON.parse(raw.startsWith('{') ? raw : `{${raw}}`)
    if (typeof row.label === 'string' && Array.isArray(row.cells)) {
      const names = [typeof row.group === 'string' ? row.group : '', row.label, operand.label]
      return { label: [...new Set(names.filter(Boolean))].join(' · '), quote: '' }
    }
  } catch { /* Ordinary verbatim prose needs no table-row formatting. */ }
  return { label: operand.label, quote: operand.quote }
}

export function ChatMessage({
  message,
  onOpenSource,
  onFollowup,
  busy = false
}: {
  message: MessageWithError
  onOpenSource?: OpenSource
  onFollowup?: (question: string) => void
  busy?: boolean
}) {
  const { t } = useTranslation('retrieval')
  const [katexPlugin, setKatexPlugin] = useState<((options?: KaTeXOptions) => any) | null>(null)
  const [openSection, setOpenSection] = useState<'sources' | 'approach' | 'explore' | 'calculations' | null>(null)
  const [copied, setCopied] = useState(false)
  useEffect(() => {
    import('rehype-katex').then((module) => setKatexPlugin(() => module.default)).catch(() => {})
  }, [])
  const content = message.isError ? localizeRetrievalMessage(answerText(message)) : answerText(message)
  const { answer, sources } = splitAnswerSources(content)
  const isUser = message.role === 'user'
  const references = (message.references || []).filter((reference) => {
    if (message.cited_reference_ids !== undefined)
      return message.cited_reference_ids.map(String).includes(String(reference.reference_id))
    const href = referenceUrl(reference)
    return (
      href &&
      (content.includes(href) ||
        (reference.reference_id !== undefined &&
          new RegExp(
            `\\[${String(reference.reference_id).replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\]`
          ).test(content)))
    )
  })
  const plan = message.retrieval_plan
  const tablesSearched = plan?.needs?.quantitative || plan?.needs_tables
  const methodsSearched = plan?.needs?.methods || plan?.needs_methods
  const queries = (plan?.queries || plan?.subqueries || [])
    .map((query) => (typeof query === 'string' ? query : query.query || ''))
    .filter(Boolean)
  const hasApproach = !!(plan || message.pathrag || message.media)
  const exploration = message.exploration
  const hasExploration = !!(
    exploration?.related?.length ||
    exploration?.omitted_tables?.length ||
    exploration?.uncovered?.length
  )
  const count = message.document_ids?.length
  const link = ({ href, children }: { href?: string; children?: ReactNode }) => {
    const internal = href && sourcePanelUrl(href, window.location.origin)
    const reference = message.references?.find((item) => referenceUrl(item) === href)
    const label =
      typeof children === 'string' || typeof children === 'number' ? String(children) : ''
    const compactCitation = !!internal && /^\[?\d+\]?$/.test(label.trim())
    const citationTitle = t('chat.citation', { label, title: reference?.title || reference?.document_title || t('chat.openOriginal') }) + (reference?.pages?.length ? t('chat.pages', { pages: reference.pages.join(', ') }) : '')
    return (
      <a
        href={href}
        target={internal ? undefined : '_blank'}
        rel="noopener noreferrer"
        title={compactCitation ? citationTitle : undefined}
        aria-label={compactCitation ? citationTitle : undefined}
        className={cn(
          'font-medium text-sky-800 underline decoration-sky-300 underline-offset-3 hover:text-sky-950 dark:text-sky-300',
          internal &&
            'rounded-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-sky-600',
          compactCitation &&
            'relative -top-px mx-0.5 inline-flex items-center rounded border border-sky-200/80 bg-sky-50 px-1.5 text-[11px] leading-[1.4] font-semibold no-underline hover:bg-sky-100 dark:border-sky-800 dark:bg-sky-950 dark:hover:bg-sky-900'
        )}
        onClick={(event) => {
          if (
            href &&
            internal &&
            onOpenSource &&
            !event.metaKey &&
            !event.ctrlKey &&
            !event.shiftKey &&
            event.button === 0
          ) {
            event.preventDefault()
            onOpenSource(
              href,
              reference?.title ||
                reference?.document_title ||
                (typeof children === 'string' && children.length > 4 ? children : t('source.passage')),
              event.currentTarget
            )
          }
        }}
      >
        {children}
      </a>
    )
  }
  const markdown = (text: string) => (
    <ReactMarkdown
      remarkPlugins={[remarkGfm, remarkMath]}
      rehypePlugins={
        katexPlugin ? [[katexPlugin, { throwOnError: false, strict: false, trust: false }]] : []
      }
      components={{
        a: link,
        code: ({ className, children }) => (
          <CodeHighlight
            className={className}
            renderAsDiagram={!message.isThinking}
            messageRole={isUser ? 'user' : 'assistant'}
          >
            {children}
          </CodeHighlight>
        ),
        table: AnswerTable,
        th: ({ children, style }) => (
          <th style={style} scope="col">
            {children}
          </th>
        )
      }}
    >
      {text}
    </ReactMarkdown>
  )
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(content)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1800)
    } catch {
      setCopied(false)
    }
  }

  if (isUser)
    return (
      <div className="ml-auto max-w-[90%] rounded-2xl rounded-br-sm bg-sky-50 px-5 py-3 text-[15px] leading-7 text-slate-900 dark:bg-sky-950 dark:text-slate-100">
        <p className="break-words whitespace-pre-wrap">{content}</p>
      </div>
    )
  return (
    <article aria-label={t('chat.answerLabel')} className="w-full min-w-0">
      <div className="mb-3 flex items-center gap-2 text-xs font-semibold tracking-wide text-sky-900 dark:text-sky-300">
        <span className="flex size-6 items-center justify-center rounded-md bg-sky-900 text-[9px] tracking-normal text-white">
          SCP
        </span>{' '}
        {t('chat.brand')}
      </div>
      {message.isThinking && <AnswerProgress progress={message.progress} />}
      <div
        className={cn(
          'prose prose-slate prose-sm dark:prose-invert prose-headings:font-semibold prose-headings:tracking-tight prose-p:my-3 prose-li:my-1 prose-a:no-underline max-w-none text-[15px] leading-7 break-words',
          message.isError && 'text-red-700 dark:text-red-300'
        )}
      >
        {markdown(answer)}
      </div>
      {!message.isThinking && <RequestUsageDetails usage={message.request_usage} audit={message.context_audit} />}
      {message.source_coverage?.missing?.length ? (
        <p className="mt-4 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs leading-5 text-amber-900">
          {t('chat.unavailableSources', { titles: message.source_coverage.missing.map((item) => item.title).join('; ') })}
        </p>
      ) : null}
      {!message.isThinking && content && !message.isError && (
        <>
          <div className="mt-5 flex flex-wrap items-center gap-1 border-t border-slate-100 pt-3 dark:border-slate-800">
            <Button
              variant="ghost"
              size="sm"
              className="text-muted-foreground h-8 gap-1.5 text-xs"
              aria-expanded={openSection === 'sources'}
              onClick={() => setOpenSection(openSection === 'sources' ? null : 'sources')}
            >
              <BookOpen className="size-3.5" />
              {t('chat.sources')}{references.length ? ` · ${references.length}` : ''}
              <ChevronDown className={cn('size-3', openSection === 'sources' && 'rotate-180')} />
            </Button>
            {hasApproach && (
              <Button
                variant="ghost"
                size="sm"
                className="text-muted-foreground h-8 gap-1.5 text-xs"
                aria-expanded={openSection === 'approach'}
                onClick={() => setOpenSection(openSection === 'approach' ? null : 'approach')}
              >
                <Search className="size-3.5" />
                {t('chat.approach')}
                <ChevronDown className={cn('size-3', openSection === 'approach' && 'rotate-180')} />
              </Button>
            )}
            {hasExploration && (
              <Button
                variant="ghost"
                size="sm"
                className="text-muted-foreground h-8 gap-1.5 text-xs"
                aria-expanded={openSection === 'explore'}
                onClick={() => setOpenSection(openSection === 'explore' ? null : 'explore')}
              >
                <GitBranch className="size-3.5" />
                {t('chat.explore')}
                <ChevronDown className={cn('size-3', openSection === 'explore' && 'rotate-180')} />
              </Button>
            )}
            {!!message.calculations?.length && (
              <Button variant="ghost" size="sm" className="text-muted-foreground h-8 gap-1.5 text-xs"
                aria-expanded={openSection === 'calculations'}
                onClick={() => setOpenSection(openSection === 'calculations' ? null : 'calculations')}>
                <Calculator className="size-3.5" />
                {t('chat.calculation')}
                <ChevronDown className={cn('size-3', openSection === 'calculations' && 'rotate-180')} />
              </Button>
            )}
            {onFollowup && (
              <Button
                variant="ghost"
                size="sm"
                className="text-muted-foreground h-8 gap-1.5 text-xs"
                disabled={busy}
                onClick={() =>
                  onFollowup(
                    'Hoe is dit onderzocht en wat zijn de beperkingen van de bevindingen in je vorige antwoord?'
                  )
                }
                title={t('chat.followupHint')}
                aria-label={t('chat.followupLabel')}
              >
                <Microscope className="size-3.5" />
                {t('chat.methods')}
              </Button>
            )}
            <Button
              variant="ghost"
              size="icon"
              className="text-muted-foreground ml-auto size-8"
              onClick={copy}
              aria-label={copied ? t('chat.copied') : t('chat.copy')}
            >
              {copied ? <Check className="size-3.5" /> : <Copy className="size-3.5" />}
            </Button>
          </div>
          {openSection === 'calculations' && (
            <div className="mt-3 rounded-xl border border-slate-200 bg-slate-50 p-4 text-sm dark:border-slate-700 dark:bg-slate-900">
              <p className="mb-3 text-xs text-slate-600 dark:text-slate-400">
                {t('chat.calculationNote')}
              </p>
              {message.calculations?.map((calculation, index) => (
                <div key={index}>
                  <p className="font-semibold">
                    {t(`chat.operation.${calculation.operation}`)}:
                    {' '}{calculation.approximate ? t('chat.approximate') : ''}{calculationValue(calculation.result)} {calculation.unit}
                  </p>
                  <ul className="mt-2 space-y-2">
                    {calculation.operands.map((operand, position) => {
                      const source = message.references?.find((reference) => String(reference.reference_id) === operand.reference_id)
                      const description = calculationOperand(operand)
                      return <li key={position} className="rounded-md border border-slate-200 bg-white p-2 dark:border-slate-700 dark:bg-slate-950">
                        <span className="font-medium">{description.label}: {operand.literal} {operand.unit}</span>
                        {' '}{source && link({ href: referenceUrl(source), children: `[${operand.reference_id}]` })}
                        {description.quote && <blockquote className="mt-1 text-xs text-slate-500">{description.quote}</blockquote>}
                      </li>
                    })}
                  </ul>
                </div>
              ))}
            </div>
          )}
          {openSection === 'explore' && (
            <section
              aria-label={t('chat.exploreLabel')}
              className="mt-2 space-y-4 rounded-xl border bg-slate-50/70 p-4 text-sm dark:bg-slate-900/40"
            >
              {!!exploration?.related?.length && (
                <div>
                  <h3 className="mb-1 font-medium">{t('chat.related')}</h3>
                  <p className="text-muted-foreground mb-3 text-xs leading-5">
                    {t('chat.graphCaution')}
                  </p>
                  <ul className="space-y-2">
                    {exploration.related.map((item, index) => (
                      <li key={index} className="bg-background rounded-lg border p-3">
                        <p className="mb-2 leading-6 font-medium">{item.concepts.join(' — ')}</p>
                        <div className="flex flex-wrap gap-x-3 gap-y-1 text-xs">
                          {item.sources.map((source) => (
                            <span key={source.evidence_id}>
                              {link({
                                href: referenceUrl(source),
                                children: `${source.title} · p. ${source.pages?.join(', ')}`
                              })}
                            </span>
                          ))}
                        </div>
                        {onFollowup && (
                          <Button
                            variant="ghost"
                            size="sm"
                            disabled={busy}
                            className="mt-2 h-auto px-0 text-xs text-sky-800 dark:text-sky-300"
                            onClick={() =>
                              onFollowup(
                                `Wat zeggen de geselecteerde bronnen over het verband tussen ${item.concepts.join(' en ')}? Benoem ook de grenzen van het bewijs.`
                              )
                            }
                          >
                            {t('chat.followup')}
                          </Button>
                        )}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              {!!exploration?.omitted_tables?.length && (
                <div>
                  <h3 className="mb-2 font-medium">{t('chat.omitted')}</h3>
                  <ul className="space-y-2 text-xs">
                    {exploration.omitted_tables.map((item) => (
                      <li key={item.evidence_id}>
                        {link({
                          href: referenceUrl(item),
                          children: `${item.labels.join(', ')} · ${item.title}`
                        })}
                        <p className="text-muted-foreground mt-1">
                          {t('chat.tableBudget')}
                        </p>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              {!!exploration?.uncovered?.length && (
                <div>
                  <h3 className="mb-1 font-medium">{t('chat.uncovered')}</h3>
                  <p className="text-muted-foreground mb-2 text-xs">
                    {t('chat.gaps')}
                  </p>
                  <ul className="list-disc space-y-1 pl-5 text-xs">
                    {exploration.uncovered.map((item, index) => (
                      <li key={index}>{item}</li>
                    ))}
                  </ul>
                </div>
              )}
            </section>
          )}
          {openSection === 'sources' && (
            <section
              aria-label={t('chat.sourcesLabel')}
              className="mt-2 rounded-xl border bg-slate-50/70 p-4 dark:bg-slate-900/40"
            >
              <p className="text-muted-foreground mb-3 text-xs leading-5">
                {message.document_ids === undefined
                  ? t('chat.scopeUnknown')
                  : message.document_ids === null
                    ? t('chat.scopeAll')
                    : t('chat.scopeSelected', { count })}{' '}
                {t('chat.sourceHint')}
              </p>
              {sources ? (
                <div className="prose prose-sm dark:prose-invert max-w-none">
                  {markdown(sources)}
                </div>
              ) : references.length ? (
                <ol className="space-y-2 text-sm">
                  {references.map((reference, index) => (
                    <li key={reference.evidence_id || index}>
                      {link({
                        href: referenceUrl(reference),
                        children: `${reference.reference_id ?? index + 1}. ${reference.title || reference.document_title || t('source.passage')}${reference.pages?.length ? t('chat.pages', { pages: reference.pages.join(', ') }) : ''}`
                      })}
                    </li>
                  ))}
                </ol>
              ) : (
                <p className="text-muted-foreground text-sm">
                  {t('chat.noSources')}
                </p>
              )}
            </section>
          )}
          {openSection === 'approach' && (
            <section
              aria-label={t('chat.approachLabel')}
              className="mt-2 space-y-3 rounded-xl border bg-slate-50/70 p-4 text-sm dark:bg-slate-900/40"
            >
              {plan?.resolved_query && (
                <div>
                  <h3 className="mb-1 font-medium">{t('chat.questionContext')}</h3>
                  <p className="text-muted-foreground">{plan.resolved_query}</p>
                </div>
              )}
              {queries.length > 0 && (
                <div>
                  <h3 className="mb-2 font-medium">{t('chat.queries')}</h3>
                  <ul className="text-muted-foreground list-disc space-y-1 pl-5">
                    {queries.map((query, index) => (
                      <li key={index}>{query}</li>
                    ))}
                  </ul>
                </div>
              )}
              {!!plan?.aspects?.length && (
                <p>
                  <span className="font-medium">{t('chat.aspects')}</span>
                  {plan.aspects.join('; ')}
                </p>
              )}
              {(tablesSearched || methodsSearched) && (
                <p className="text-muted-foreground">
                  {tablesSearched
                    ? t('chat.tablesSearched')
                    : ''}
                  {methodsSearched ? t('chat.methodsSearched') : ''}
                </p>
              )}
              {!!message.media?.objects.length && (
                <p className="text-muted-foreground">
                  {t('chat.media', { count: message.media.objects.length })}
                </p>
              )}
              {message.pathrag && (
                <div>
                  <h3 className="mb-2 flex items-center gap-2 font-medium">
                    <GitBranch className="size-4" />
                    {t('chat.graph')}
                  </h3>
                  {message.pathrag.paths.length ? (
                    <>
                      <p className="text-muted-foreground mb-2 text-xs">
                        {t('chat.graphEvidence')}
                      </p>
                      <ul className="text-muted-foreground space-y-2 text-xs">
                        {message.pathrag.paths.slice(0, 6).map((path, index) => (
                          <li
                            key={index}
                            className="bg-background rounded-md border px-3 py-2 leading-6"
                          >
                            {path.nodes.join(' — ')}
                          </li>
                        ))}
                      </ul>
                      {message.pathrag.paths.length > 6 && (
                        <p className="text-muted-foreground mt-2 text-xs">
                          {t('chat.moreConnections', { count: message.pathrag.paths.length - 6 })}
                        </p>
                      )}
                    </>
                  ) : (
                    <p className="text-muted-foreground text-xs">
                      {t('chat.noConnections')}
                    </p>
                  )}
                </div>
              )}
              {!queries.length &&
                !plan?.aspects?.length &&
                !message.pathrag &&
                !message.media?.objects.length && (
                  <p className="text-muted-foreground">
                    {t('chat.noApproach')}
                  </p>
                )}
            </section>
          )}
        </>
      )}
    </article>
  )
}

interface CodeHighlightProps {
  inline?: boolean
  className?: string
  children?: ReactNode
  renderAsDiagram?: boolean // Flag to indicate if rendering as diagram should be attempted
  messageRole?: 'user' | 'assistant' // Message role for context-aware styling
}

// Check if it is a large JSON
const isLargeJson = (language: string | undefined, content: string | undefined): boolean => {
  if (!content || language !== 'json') return false
  return content.length > 5000 // JSON larger than 5KB is considered large JSON
}

// Memoize the CodeHighlight component
const CodeHighlight = memo(
  ({
    inline,
    className,
    children,
    renderAsDiagram = false,
    messageRole,
    ...props
  }: CodeHighlightProps) => {
    const { t } = useTranslation('retrieval')
    const { theme } = useTheme()
    const [hasRendered, setHasRendered] = useState(false) // State to track successful render
    const match = className?.match(/language-(\w+)/)
    const language = match ? match[1] : undefined
    const mermaidRef = useRef<HTMLDivElement>(null)
    const debounceTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null) // Use ReturnType for better typing

    // Get the content string, check if it is a large JSON
    const contentStr = String(children || '').replace(/\n$/, '')
    const isLargeJsonBlock = isLargeJson(language, contentStr)

    // Handle Mermaid rendering with debounce
    useEffect(() => {
      let cancelled = false
      // Effect should run when renderAsDiagram becomes true or hasRendered changes.
      // The actual rendering logic inside checks language and hasRendered state.
      if (renderAsDiagram && !hasRendered && language === 'mermaid' && mermaidRef.current) {
        const container = mermaidRef.current // Capture ref value

        // Clear previous timer if dependencies change before timeout (e.g., renderAsDiagram flips quickly)
        if (debounceTimerRef.current) {
          clearTimeout(debounceTimerRef.current)
        }

        debounceTimerRef.current = setTimeout(async () => {
          if (!container) return // Container might have unmounted

          // Double check hasRendered state inside timeout, in case it changed rapidly
          if (hasRendered) return

          try {
            const { default: mermaid } = await import('mermaid')
            if (cancelled || mermaidRef.current !== container) return
            // Initialize mermaid config
            mermaid.initialize({
              startOnLoad: false,
              theme: theme === 'dark' ? 'dark' : 'default',
              securityLevel: 'loose',
              suppressErrorRendering: true
            })

            // Show loading indicator
            container.innerHTML =
              '<div class="flex justify-center items-center p-4"><svg class="animate-spin h-5 w-5 text-primary" xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24"><circle class="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" stroke-width="4"></circle><path class="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"></path></svg></div>'

            // Preprocess mermaid content
            const rawContent = String(children).replace(/\n$/, '').trim()

            // Heuristic check for potentially complete graph definition
            const looksPotentiallyComplete =
              rawContent.length > 10 &&
              (rawContent.startsWith('graph') ||
                rawContent.startsWith('sequenceDiagram') ||
                rawContent.startsWith('classDiagram') ||
                rawContent.startsWith('stateDiagram') ||
                rawContent.startsWith('gantt') ||
                rawContent.startsWith('pie') ||
                rawContent.startsWith('flowchart') ||
                rawContent.startsWith('erDiagram'))

            if (!looksPotentiallyComplete) {
              console.log(
                'Mermaid content might be incomplete, skipping render attempt:',
                rawContent
              )
              // Optionally keep loading indicator or show a message
              // container.innerHTML = '<p class="text-sm text-muted-foreground">Waiting for complete diagram...</p>';
              return
            }

            const processedContent = rawContent
              .split('\n')
              .map((line) => {
                const trimmedLine = line.trim()
                if (trimmedLine.startsWith('subgraph')) {
                  const parts = trimmedLine.split(' ')
                  if (parts.length > 1) {
                    const title = parts.slice(1).join(' ').replace(/["']/g, '')
                    return `subgraph "${title}"`
                  }
                }
                return trimmedLine
              })
              .filter((line) => !line.trim().startsWith('linkStyle'))
              .join('\n')

            const mermaidId = `mermaid-${Date.now()}`
            mermaid
              .render(mermaidId, processedContent)
              .then(({ svg, bindFunctions }) => {
                // Check ref and hasRendered state again inside async callback
                if (mermaidRef.current === container && !hasRendered) {
                  container.innerHTML = svg
                  setHasRendered(true) // Mark as rendered successfully
                  if (bindFunctions) {
                    try {
                      bindFunctions(container)
                    } catch (bindError) {
                      console.error('Mermaid bindFunctions error:', bindError)
                      container.innerHTML +=
                        '<p class="text-orange-500 text-xs">' + t('chat.diagramLimited') + '</p>'
                    }
                  }
                } else if (mermaidRef.current !== container) {
                  console.log('Mermaid container changed before rendering completed.')
                }
              })
              .catch((error) => {
                console.error('Mermaid rendering promise error (debounced):', error)
                console.error('Failed content (debounced):', processedContent)
                if (mermaidRef.current === container) {
                  const errorMessage = error instanceof Error ? error.message : String(error)
                  const errorPre = document.createElement('pre')
                  errorPre.className = 'text-red-500 text-xs whitespace-pre-wrap break-words'
                  errorPre.textContent = t('chat.diagramError', { error: errorMessage }) + '\n\n' + processedContent
                  container.innerHTML = ''
                  container.appendChild(errorPre)
                }
              })
          } catch (error) {
            console.error('Mermaid synchronous error (debounced):', error)
            console.error('Failed content (debounced):', String(children))
            if (mermaidRef.current === container) {
              const errorMessage = error instanceof Error ? error.message : String(error)
              const errorPre = document.createElement('pre')
              errorPre.className = 'text-red-500 text-xs whitespace-pre-wrap break-words'
              errorPre.textContent = t('chat.diagramError', { error: errorMessage })
              container.innerHTML = ''
              container.appendChild(errorPre)
            }
          }
        }, 300) // Debounce delay
      }

      // Cleanup function to clear the timer on unmount or before re-running effect
      return () => {
        cancelled = true
        if (debounceTimerRef.current) {
          clearTimeout(debounceTimerRef.current)
        }
      }
      // Dependencies: renderAsDiagram ensures effect runs when diagram should be shown.
      // Dependencies include all values used inside the effect to satisfy exhaustive-deps.
      // The !hasRendered check prevents re-execution of render logic after success.
    }, [renderAsDiagram, hasRendered, language, children, theme, t]) // Add children and theme back

    // For large JSON, skip syntax highlighting completely and use a simple pre tag
    if (isLargeJsonBlock) {
      return (
        <pre className="bg-muted overflow-x-auto rounded-md p-4 font-mono text-sm break-words whitespace-pre-wrap">
          {contentStr}
        </pre>
      )
    }

    // Render based on language type
    // If it's a mermaid language block and rendering as diagram is not requested (e.g., incomplete stream), display as plain text
    if (language === 'mermaid' && !renderAsDiagram) {
      return (
        <Suspense fallback={<pre className="overflow-x-auto whitespace-pre-wrap">{contentStr}</pre>}>
        <SyntaxBlock
          theme={theme}
          PreTag="div"
          language="text" // Use text as language to avoid syntax highlighting errors
          {...props}
        >
          {contentStr}
        </SyntaxBlock>
      </Suspense>
      )
    }

    // If it's a mermaid language block and the message is complete, render as diagram
    if (language === 'mermaid') {
      // Container for Mermaid diagram
      return <div className="mermaid-diagram-container my-4 overflow-x-auto" ref={mermaidRef}></div>
    }

    // ReactMarkdown determines inline vs block based on markdown syntax
    // Inline code: `code` (no className with language)
    // Block code: ```language (has className like "language-js")
    // If there's no language className and no explicit inline prop, it's likely inline code
    const isInline = inline ?? !className?.startsWith('language-')

    // Generate dynamic inline code styles based on message role and theme
    const getInlineCodeStyles = () => {
      if (messageRole === 'user') {
        // User messages have dark background (bg-primary), need light inline code
        return theme === 'dark'
          ? 'bg-primary-foreground/20 text-primary-foreground border border-primary-foreground/30'
          : 'bg-primary-foreground/20 text-primary-foreground border border-primary-foreground/30'
      } else {
        // Assistant messages have light background (bg-muted), need contrasting inline code
        return theme === 'dark'
          ? 'bg-muted-foreground/20 text-muted-foreground border border-muted-foreground/30'
          : 'bg-slate-200 text-slate-800 border border-slate-300'
      }
    }

    // Handle non-Mermaid code blocks
    return !isInline ? (
      <Suspense fallback={<pre className="overflow-x-auto whitespace-pre-wrap">{contentStr}</pre>}>
        <SyntaxBlock
        theme={theme}
        PreTag="div"
        language={language}
        {...props}
      >
        {contentStr}
      </SyntaxBlock>
      </Suspense>
    ) : (
      // Handle inline code with context-aware styling
      <code
        className={cn(
          className,
          'mx-1 rounded-sm px-1 py-0.5 font-mono text-sm',
          getInlineCodeStyles()
        )}
        {...props}
      >
        {children}
      </code>
    )
  }
)

// Assign display name for React DevTools
CodeHighlight.displayName = 'CodeHighlight'

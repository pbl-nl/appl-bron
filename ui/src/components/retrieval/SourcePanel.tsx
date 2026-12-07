import { useTranslation } from 'react-i18next'
import { useEffect, useRef, useState } from 'react'
import { ExternalLink, X } from 'lucide-react'
import Button from '@/components/ui/Button'
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '@/components/ui/Dialog'

export type ActiveSource = { url: string; title: string; trigger?: HTMLElement }
export function sourceViewerLinks(href: string, origin: string, language: string) {
  const embedded = new URL(href, origin)
  embedded.searchParams.set('lang', language === 'en' ? 'en' : 'nl')
  const external = new URL(embedded)
  external.searchParams.delete('embedded')
  return { embedded: embedded.href, external: external.href }
}
export default function SourcePanel({
  source,
  onClose
}: {
  source: ActiveSource
  onClose: () => void
}) {
  const { t, i18n } = useTranslation('retrieval')
  const [narrow, setNarrow] = useState(() => window.innerWidth < 1100)
  const closeRef = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    const query = window.matchMedia('(max-width: 1099px)')
    const resize = () => setNarrow(query.matches)
    query.addEventListener('change', resize)
    return () => query.removeEventListener('change', resize)
  }, [])
  useEffect(() => {
    if (!narrow) closeRef.current?.focus()
  }, [source.url, narrow])
  const viewerUrls = sourceViewerLinks(source.url, window.location.origin, i18n.resolvedLanguage || 'nl')
  const content = (
    <>
      <div className="flex shrink-0 items-center gap-2 border-b px-4 py-3">
        <div className="min-w-0 flex-1">
          <p className="text-[10px] font-semibold tracking-widest text-sky-800 uppercase dark:text-sky-300">
            {t('source.back')}
          </p>
          <h2 className="mt-1 truncate text-sm font-semibold">{source.title}</h2>
        </div>
        <a
          href={viewerUrls.external}
          target="_blank"
          rel="noopener noreferrer"
          aria-label={t('source.newTab')}
          className="text-muted-foreground hover:bg-muted rounded p-2"
        >
          <ExternalLink className="size-4" />
        </a>
        {!narrow && (
          <Button
            ref={closeRef}
            size="icon"
            variant="ghost"
            aria-label={t('source.close')}
            onClick={onClose}
          >
            <X className="size-4" />
          </Button>
        )}
      </div>
      <iframe
        key={source.url}
        src={viewerUrls.embedded}
        title={t('source.title', { title: source.title })}
        className="min-h-0 w-full flex-1 border-0 bg-white"
      />
    </>
  )
  if (narrow)
    return (
      <Dialog
        open
        onOpenChange={(open) => {
          if (!open) onClose()
        }}
      >
        <DialogContent
          className="flex h-[92dvh] w-[96vw] max-w-none flex-col gap-0 overflow-hidden rounded-xl p-0 pt-9"
          onCloseAutoFocus={(event) => {
            event.preventDefault()
            source.trigger?.focus()
          }}
        >
          <DialogTitle className="sr-only">{t('source.passage')}</DialogTitle>
          <DialogDescription className="sr-only">
            {t('source.description')}
          </DialogDescription>
          {content}
        </DialogContent>
      </Dialog>
    )
  return (
    <aside
      aria-label={t('source.passage')}
      className="bg-background flex w-[46%] max-w-[760px] min-w-[430px] shrink-0 flex-col overflow-hidden rounded-xl border shadow-sm"
      onKeyDown={(event) => {
        if (event.key === 'Escape') onClose()
      }}
    >
      {content}
    </aside>
  )
}

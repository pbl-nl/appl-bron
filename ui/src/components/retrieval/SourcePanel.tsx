import { useEffect, useRef, useState } from 'react'
import { ExternalLink, X } from 'lucide-react'
import Button from '@/components/ui/Button'
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '@/components/ui/Dialog'

export type ActiveSource = { url: string; title: string; trigger?: HTMLElement }
export default function SourcePanel({
  source,
  onClose
}: {
  source: ActiveSource
  onClose: () => void
}) {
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
  const content = (
    <>
      <div className="flex shrink-0 items-center gap-2 border-b px-4 py-3">
        <div className="min-w-0 flex-1">
          <p className="text-[10px] font-semibold tracking-widest text-sky-800 uppercase dark:text-sky-300">
            Terug naar de bron
          </p>
          <h2 className="mt-1 truncate text-sm font-semibold">{source.title}</h2>
        </div>
        <a
          href={source.url.replace(/[?&]embedded=1/, '')}
          target="_blank"
          rel="noopener noreferrer"
          aria-label="Bron openen in een nieuw tabblad"
          className="text-muted-foreground hover:bg-muted rounded p-2"
        >
          <ExternalLink className="size-4" />
        </a>
        {!narrow && (
          <Button
            ref={closeRef}
            size="icon"
            variant="ghost"
            aria-label="Bronpaneel sluiten"
            onClick={onClose}
          >
            <X className="size-4" />
          </Button>
        )}
      </div>
      <iframe
        key={source.url}
        src={source.url}
        title={`Bronpassage: ${source.title}`}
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
          <DialogTitle className="sr-only">Bronpassage</DialogTitle>
          <DialogDescription className="sr-only">
            De oorspronkelijke bron met gemarkeerde passage. Sluit dit venster om terug te keren
            naar het antwoord.
          </DialogDescription>
          {content}
        </DialogContent>
      </Dialog>
    )
  return (
    <aside
      aria-label="Bronpassage"
      className="bg-background flex w-[46%] max-w-[760px] min-w-[430px] shrink-0 flex-col overflow-hidden rounded-xl border shadow-sm"
      onKeyDown={(event) => {
        if (event.key === 'Escape') onClose()
      }}
    >
      {content}
    </aside>
  )
}

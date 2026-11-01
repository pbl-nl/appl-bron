import { BookOpen, Check, ChevronDown, ExternalLink, Search } from 'lucide-react'
import { useState } from 'react'
import type { Publication, PublicationCatalogue } from '@/api/lightrag'
import Button from '@/components/ui/Button'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/Popover'
import { selectedDocumentIds } from './conversation'

export default function PublicationFilter({
  publications,
  selection,
  onChange,
  disabled,
  error,
  counts
}: {
  publications: Publication[]
  selection: number[] | null
  onChange: (ids: number[] | null) => void
  disabled?: boolean
  error?: string
  counts?: PublicationCatalogue['counts']
}) {
  const available = publications.map((publication, index) => publication.document_id ?? index + 1)
  const selected = selectedDocumentIds(selection, available)
  const [search, setSearch] = useState('')
  return (
    <Popover>
      <PopoverTrigger asChild>
        <Button
          variant="outline"
          size="sm"
          disabled={disabled}
          className="bg-background gap-2 rounded-full px-3 text-xs"
        >
          <BookOpen className="size-3.5" />
          Publicaties{' '}
          <span className="rounded-full bg-sky-50 px-1.5 py-0.5 text-sky-900 dark:bg-sky-950 dark:text-sky-200">
            {publications.length ? `${selected.length} van ${publications.length}` : '…'}
          </span>
          <ChevronDown className="size-3" />
        </Button>
      </PopoverTrigger>
      <PopoverContent
        align="end"
        avoidCollisions
        collisionPadding={12}
        className="w-[min(420px,calc(100vw-24px))] rounded-xl p-0"
      >
        <div className="border-b px-4 pt-4 pb-3">
          <h2 className="font-semibold">Welke publicaties wil je raadplegen?</h2>
          <p className="text-muted-foreground mt-1 text-xs leading-5">
            Nieuwe antwoorden en graafverbindingen gebruiken alleen deze selectie. Je gesprek blijft
            bewaard.
          </p>
          {counts && <p className="text-muted-foreground mt-2 text-[11px] leading-5" role="status">
            {counts.processed_registrations} verwerkte registraties · {counts.queryable} unieke publicaties beschikbaar.
            {counts.duplicate_registrations > 0 && ` ${counts.duplicate_registrations} dubbele upload(s) tellen niet extra mee.`}
            {counts.pending > 0 && ` Nog ${counts.pending} in verwerking.`}
            {counts.failed > 0 && ` ${counts.failed} verwerking(en) mislukt; zie Publicaties.`}
          </p>}
          <div className="mt-2 flex gap-2">
            <Button
              size="sm"
              variant="ghost"
              className="h-7 px-2 text-xs"
              disabled={disabled}
              onClick={() => onChange(null)}
            >
              <Check className="size-3" />
              Alles selecteren
            </Button>
            <Button
              size="sm"
              variant="ghost"
              className="h-7 px-2 text-xs"
              disabled={disabled}
              onClick={() => onChange([])}
            >
              Alles uitzetten
            </Button>
          </div>
          <div className="relative mt-3"><Search className="absolute left-2.5 top-2.5 size-3.5 text-muted-foreground" /><input aria-label="Zoeken in publicaties" placeholder="Zoek een publicatie of rapport" value={search} onChange={event => setSearch(event.target.value)} className="w-full rounded-lg border bg-background py-2 pr-3 pl-8 text-xs outline-none focus:border-sky-600" /></div>
        </div>
        <div className="max-h-[min(55vh,440px)] overflow-y-auto p-2">
          {error ? (
            <p className="p-2 text-sm text-red-700">{error}</p>
          ) : !publications.length ? (
            <p className="text-muted-foreground p-2 text-sm">Publicaties laden…</p>
          ) : (
            publications.map((publication, index) => {
              if (!`${publication.title} ${publication.filename || ''}`.toLocaleLowerCase().includes(search.toLocaleLowerCase())) return null
              const id = available[index]
              const checked = selected.includes(id)
              return (
                <div key={id} className="hover:bg-muted/60 flex gap-2 rounded-lg px-2 py-2">
                  <label className="flex flex-1 cursor-pointer gap-3">
                    <input
                      type="checkbox"
                      checked={checked}
                      disabled={disabled}
                      className="mt-1 size-4 shrink-0 accent-sky-800"
                      onChange={() =>
                        onChange(
                          checked
                            ? selected.filter((item) => item !== id)
                            : [...selected, id].sort((a, b) => a - b)
                        )
                      }
                    />
                    <span>
                      <span className="block text-sm leading-5">{publication.title}</span>
                      <span className="text-muted-foreground mt-0.5 block text-[11px]">
                        {publication.date
                          ? new Date(`${publication.date}T12:00:00`).toLocaleDateString('nl-NL', {
                              year: 'numeric',
                              month: 'short',
                              day: 'numeric'
                            })
                          : ''}
                        {publication.pages ? ` · ${publication.pages} pagina’s` : ''}
                        {publication.type?.startsWith('samenvatting') ? ' · Samenvatting' : ''}
                      </span>
                      {publication.coverage_note && publication.media_extraction_status !== 'existing' && <span className="mt-1 block text-[11px] leading-4 text-amber-800 dark:text-amber-300">{publication.coverage_note}</span>}
                    </span>
                  </label>
                  {publication.source_url && (
                    <a
                      href={publication.source_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="text-muted-foreground hover:text-primary mt-0.5 rounded p-1"
                      aria-label={`${publication.title}: publicatiepagina openen`}
                    >
                      <ExternalLink className="size-3.5" />
                    </a>
                  )}
                </div>
              )
            })
          )}
        </div>
        {publications.length > 0 && !publications.some(p => `${p.title} ${p.filename || ''}`.toLocaleLowerCase().includes(search.toLocaleLowerCase())) && <p className="px-4 pb-4 text-xs text-muted-foreground">Geen publicaties gevonden. Probeer een andere zoekterm.</p>}
        {!selected.length && publications.length > 0 && (
          <p className="border-t px-4 py-3 text-xs text-amber-800 dark:text-amber-300">
            Selecteer minstens één publicatie om een vraag te stellen.
          </p>
        )}
      </PopoverContent>
    </Popover>
  )
}

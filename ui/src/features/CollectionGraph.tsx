import { useEffect, useMemo, useRef, useState, type FormEvent } from 'react'
import Graph from 'graphology'
import Sigma from 'sigma'
import forceAtlas2 from 'graphology-layout-forceatlas2'
import {
  ArrowLeft,
  ExternalLink,
  List,
  LoaderCircle,
  Maximize,
  Network,
  Search,
  ZoomIn,
  ZoomOut
} from 'lucide-react'
import Button from '@/components/ui/Button'
import { api, collectionPath, type Collection } from '@/api/collections'

type Source = { document_id: number; title: string; url: string }
type Node = {
  id: string
  label: string
  type: string
  description: string
  degree: number
  sources: Source[]
}
type Edge = {
  source: string
  target: string
  label: string
  description: string
  sources: Source[]
}
type GraphData = {
  nodes: Node[]
  edges: Edge[]
  total_nodes: number
  total_edges: number
  limited: boolean
  focus: string | null
  revision: number
}
type Match = { id: string; label: string; degree: number }
const colors = ['#036985', '#7c3aed', '#b45309', '#15803d', '#be185d', '#475569']
const color = (type: string) =>
  colors[Array.from(type).reduce((n, c) => n + c.charCodeAt(0), 0) % colors.length]

function NetworkCanvas({
  data,
  selectNode,
  selectEdge
}: {
  data: GraphData
  selectNode: (id: string) => void
  selectEdge: (index: number) => void
}) {
  const container = useRef<HTMLDivElement>(null),
    renderer = useRef<Sigma | null>(null)
  const callbacks = useRef({ selectNode, selectEdge })
  callbacks.current = { selectNode, selectEdge }
  const [error, setError] = useState('')
  useEffect(() => {
    if (!container.current || !data.nodes.length) return
    setError('')
    const graph = new Graph({ type: 'undirected' })
    data.nodes.forEach((node, index) => {
      const angle = (2 * Math.PI * index) / data.nodes.length
      graph.addNode(node.id, {
        label: node.label,
        x: Math.cos(angle) * 100,
        y: Math.sin(angle) * 100,
        size: Math.min(8, 3 + Math.log2(1 + node.degree) / 2),
        color: color(node.type)
      })
    })
    data.edges.forEach((edge, index) =>
      graph.addEdgeWithKey(String(index), edge.source, edge.target, {
        label: edge.label,
        size: 1,
        color: '#cbd5e1'
      })
    )
    if (graph.order > 1 && graph.size)
      forceAtlas2.assign(graph, {
        iterations: 150,
        settings: {
          barnesHutOptimize: true,
          strongGravityMode: true,
          gravity: 0.1,
          adjustSizes: true,
          scalingRatio: 20,
          slowDown: 5
        }
      })
    try {
      const sigma = new Sigma(graph, container.current, {
        allowInvalidContainer: true,
        renderEdgeLabels: false,
        enableEdgeEvents: true,
        labelSize: 12,
        labelDensity: 0.2,
        labelGridCellSize: 80,
        labelRenderedSizeThreshold: 4,
        stagePadding: 35,
        defaultEdgeColor: '#cbd5e1',
        labelColor: { color: '#334155' }
      })
      renderer.current = sigma
      sigma.on('clickNode', (event) => callbacks.current.selectNode(event.node))
      sigma.on('clickEdge', (event) => callbacks.current.selectEdge(Number(event.edge)))
      sigma.on('enterNode', (event) => {
        const neighbours = new Set(graph.neighbors(event.node))
        sigma.setSetting('nodeReducer', (node, attrs) =>
          node === event.node || neighbours.has(node)
            ? { ...attrs, highlighted: node === event.node }
            : { ...attrs, color: '#e2e8f0', label: '' }
        )
        sigma.setSetting('edgeReducer', (edge, attrs) =>
          graph.hasExtremity(edge, event.node)
            ? { ...attrs, color: '#036985', size: 2 }
            : { ...attrs, hidden: true }
        )
      })
      sigma.on('leaveNode', () => {
        sigma.setSetting('nodeReducer', null)
        sigma.setSetting('edgeReducer', null)
      })
      return () => {
        sigma.kill()
        renderer.current = null
      }
    } catch {
      setError(
        'Deze browser kan de grafische weergave niet tekenen. Je kunt alle getoonde begrippen in de lijst eronder openen.'
      )
    }
  }, [data])
  return (
    <div className="relative overflow-hidden rounded-xl border bg-white">
      <div
        ref={container}
        role="img"
        aria-label="Interactieve kennisgraaf. Gebruik de begrippenlijst voor bediening met het toetsenbord."
        className="h-[440px] min-h-80 w-full"
      />
      {error && (
        <p
          role="status"
          className="absolute inset-x-5 top-5 rounded-lg bg-amber-50 p-4 text-sm text-amber-900"
        >
          {error}
        </p>
      )}
      <div className="absolute right-3 bottom-3 flex gap-1 rounded-lg border bg-white p-1 shadow-sm">
        <Button
          variant="ghost"
          size="icon"
          aria-label="Inzoomen op kennisgraaf"
          onClick={() => void renderer.current?.getCamera().animatedZoom({ duration: 250 })}
        >
          <ZoomIn className="size-4" />
        </Button>
        <Button
          variant="ghost"
          size="icon"
          aria-label="Uitzoomen op kennisgraaf"
          onClick={() => void renderer.current?.getCamera().animatedUnzoom({ duration: 250 })}
        >
          <ZoomOut className="size-4" />
        </Button>
        <Button
          variant="ghost"
          size="icon"
          aria-label="Kennisgraaf centreren"
          onClick={() => void renderer.current?.getCamera().animatedReset({ duration: 250 })}
        >
          <Maximize className="size-4" />
        </Button>
      </div>
    </div>
  )
}

export default function CollectionGraph({
  collection,
  onBack
}: {
  collection: Collection
  onBack: () => void
}) {
  const [data, setData] = useState<GraphData | null>(null),
    [focus, setFocus] = useState<string | null>(null)
  const [query, setQuery] = useState(''),
    [matches, setMatches] = useState<Match[] | null>(null)
  const [selection, setSelection] = useState<{ node?: string; edge?: number } | null>(null)
  const [busy, setBusy] = useState(false),
    [searching, setSearching] = useState(false),
    [error, setError] = useState('')
  useEffect(() => {
    const controller = new AbortController()
    setBusy(true)
    setData(null)
    setSelection(null)
    setError('')
    const suffix = '/graph?limit=160' + (focus ? '&focus=' + encodeURIComponent(focus) : '')
    api<GraphData>(collectionPath(collection.id, suffix), { signal: controller.signal })
      .then((result) => {
        if (!controller.signal.aborted) {
          setData(result)
          if (focus) setSelection({ node: focus })
        }
      })
      .catch((e) => {
        if (!controller.signal.aborted)
          setError(e instanceof Error ? e.message : 'De graaf kon niet worden geladen.')
      })
      .finally(() => {
        if (!controller.signal.aborted) setBusy(false)
      })
    return () => controller.abort()
  }, [collection.id, focus])
  const search = async (event: FormEvent) => {
    event.preventDefault()
    setSearching(true)
    setError('')
    try {
      const result = await api<{ nodes: Match[] }>(
        collectionPath(collection.id, '/graph/search?q=' + encodeURIComponent(query))
      )
      setMatches(result.nodes)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Zoeken is niet gelukt.')
      setMatches(null)
      setData(null)
    } finally {
      setSearching(false)
    }
  }
  const node = data?.nodes.find((n) => n.id === selection?.node)
  const edge = selection?.edge != null ? data?.edges[selection.edge] : undefined
  const types = useMemo(() => [...new Set(data?.nodes.map((n) => n.type) || [])].sort(), [data])
  const explore = (id: string) => {
    setFocus(id)
    setMatches(null)
    setSelection({ node: id })
  }
  return (
    <div className="mx-auto w-full max-w-6xl px-5 py-8 md:px-10">
      <button
        onClick={onBack}
        className="text-muted-foreground hover:text-foreground mb-5 flex items-center gap-2 text-sm"
      >
        <ArrowLeft className="size-4" />
        Terug naar collecties
      </button>
      <p className="text-xs font-semibold tracking-wider text-sky-800 uppercase">Kennisgraaf</p>
      <h1 className="mt-2 text-2xl font-semibold">{collection.name}</h1>
      <p className="text-muted-foreground mt-3 max-w-2xl text-sm leading-6">
        Verken begrippen en hun onderlinge verbanden. Klik op een begrip of verbinding voor uitleg
        en bronnen. De graaf is automatisch afgeleid; controleer belangrijke verbanden in de
        oorspronkelijke tekst.
      </p>
      <form onSubmit={(e) => void search(e)} className="mt-6 flex gap-2">
        <div className="relative min-w-0 flex-1">
          <Search className="text-muted-foreground absolute top-3 left-3 size-4" />
          <input
            aria-label="Zoeken in kennisgraaf"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            maxLength={300}
            placeholder="Zoek een begrip in de hele collectie"
            className="bg-background w-full rounded-lg border py-2.5 pr-3 pl-10 text-sm"
          />
        </div>
        <Button type="submit" disabled={searching || !query.trim()}>
          {searching ? <LoaderCircle className="size-4 animate-spin" /> : 'Zoeken'}
        </Button>
      </form>
      {matches && (
        <div className="mt-3 max-h-56 overflow-auto rounded-xl border">
          {matches.map((match) => (
            <button
              key={match.id}
              onClick={() => explore(match.id)}
              className="hover:bg-muted flex w-full items-center justify-between gap-3 border-b px-4 py-3 text-left text-sm last:border-0"
            >
              <span className="break-words">{match.label}</span>
              <span className="text-muted-foreground shrink-0 text-xs">
                {match.degree} verbanden
              </span>
            </button>
          ))}
          {!matches.length && (
            <p className="text-muted-foreground p-4 text-sm">
              Geen begrippen gevonden. Probeer een andere term.
            </p>
          )}
        </div>
      )}
      {error && (
        <p role="alert" className="mt-5 rounded-xl bg-red-50 p-4 text-sm text-red-800">
          {error}
        </p>
      )}
      {busy ? (
        <p role="status" className="text-muted-foreground mt-10 flex items-center gap-2 text-sm">
          <LoaderCircle className="size-4 animate-spin" />
          Kennisgraaf laden…
        </p>
      ) : data && data.nodes.length ? (
        <>
          <div className="mt-6 mb-4 flex flex-wrap items-center justify-between gap-3">
            <p className="text-muted-foreground text-xs">
              {data.nodes.length} van {data.total_nodes.toLocaleString('nl-NL')} begrippen ·{' '}
              {data.edges.length} getoonde verbanden
              {data.limited && ' · overzicht beperkt voor leesbaarheid'}
            </p>
            {focus && (
              <Button variant="outline" size="sm" onClick={() => setFocus(null)}>
                Hele collectie verkennen
              </Button>
            )}
          </div>
          <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_300px]">
            <NetworkCanvas
              data={data}
              selectNode={(id) => setSelection({ node: id })}
              selectEdge={(index) => setSelection({ edge: index })}
            />
            <aside
              aria-label="Details van het geselecteerde begrip of verband"
              className="rounded-xl border p-5"
            >
              {node || edge ? (
                <>
                  <p className="text-[11px] font-semibold tracking-wider text-sky-800 uppercase">
                    {node ? node.type : 'Verband'}
                  </p>
                  <h2 className="mt-2 text-lg font-semibold break-words">
                    {node ? node.label : `${edge!.source} — ${edge!.target}`}
                  </h2>
                  <p className="text-muted-foreground mt-3 text-sm leading-6 whitespace-pre-line">
                    {node?.description ||
                      edge?.description ||
                      'Er is geen verdere toelichting beschikbaar.'}
                  </p>
                  {node && (
                    <Button
                      className="mt-4"
                      variant="outline"
                      size="sm"
                      onClick={() => explore(node.id)}
                    >
                      <Network className="mr-2 size-4" />
                      Verken dit begrip
                    </Button>
                  )}
                  <h3 className="mt-6 mb-2 text-xs font-semibold">Bronnen</h3>
                  <ul className="space-y-2">
                    {(node?.sources || edge?.sources || []).map((source) => (
                      <li key={source.document_id}>
                        <a
                          href={source.url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="flex items-start gap-2 text-xs leading-5 text-sky-800 underline underline-offset-2"
                        >
                          <ExternalLink className="mt-1 size-3 shrink-0" />
                          {source.title}
                        </a>
                      </li>
                    ))}
                  </ul>
                  {!(node?.sources || edge?.sources || []).length && (
                    <p className="text-muted-foreground text-xs">
                      Geen afzonderlijke bronpassage beschikbaar.
                    </p>
                  )}
                </>
              ) : (
                <>
                  <Network className="size-6 text-sky-800" />
                  <h2 className="mt-4 font-semibold">Ontdek een verband</h2>
                  <p className="text-muted-foreground mt-2 text-sm leading-6">
                    Klik op een punt of lijn. Zoom in om meer labels te lezen, of zoek gericht op
                    een begrip.
                  </p>
                </>
              )}
            </aside>
          </div>
          <div className="mt-3 flex flex-wrap gap-x-4 gap-y-2">
            {types.map((type) => (
              <span
                key={type}
                className="text-muted-foreground flex items-center gap-1.5 text-[11px]"
              >
                <span className="size-2 rounded-full" style={{ background: color(type) }} />
                {type}
              </span>
            ))}
          </div>
          <details className="mt-6 rounded-xl border p-4">
            <summary className="cursor-pointer text-sm font-medium">
              <List className="mr-2 inline size-4" />
              Getoonde begrippen als lijst
            </summary>
            <p className="text-muted-foreground mt-2 text-xs">
              Dezelfde begrippen als in de tekening; ook te bedienen met het toetsenbord.
            </p>
            <div className="mt-3 grid max-h-72 gap-1 overflow-auto sm:grid-cols-2">
              {data.nodes.map((n) => (
                <button
                  key={n.id}
                  onClick={() => setSelection({ node: n.id })}
                  className="hover:bg-muted rounded-lg px-3 py-2 text-left text-sm focus-visible:outline-sky-700"
                >
                  {n.label}
                  <span className="text-muted-foreground ml-2 text-xs">{n.degree}</span>
                </button>
              ))}
            </div>
          </details>
        </>
      ) : (
        data && (
          <p className="text-muted-foreground mt-8 rounded-xl border border-dashed p-8 text-sm">
            Deze collectie bevat nog geen kennisgraaf. Die verschijnt nadat documenten zijn
            verwerkt.
          </p>
        )
      )}
    </div>
  )
}

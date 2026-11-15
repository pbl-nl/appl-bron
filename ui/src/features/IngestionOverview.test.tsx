import { expect, test } from 'bun:test'
import { renderToStaticMarkup } from 'react-dom/server'
import IngestionOverview from './IngestionOverview'
import type { IngestionStatus } from '@/api/ingestion'

const status: IngestionStatus = {
  collections: [{ id: 'personal', name: 'Mijn onderzoek', description: '', kind: 'personal', can_write: true, visibility: 'groups', document_count: 1, pending_count: 2, queued_count: 1, running_count: 1, failed_count: 1, total_count: 4 }],
  jobs: [
    { id: 'queued', collection_id: 'personal', document_id: 1, title: 'Wachtend document', filename: 'queued.txt', folder: '', status: 'pending', stage: 'In wachtrij', error: null, updated_at: '', mine: true },
    { id: 'running', collection_id: 'personal', document_id: 2, title: 'Lopend document', filename: 'running.txt', folder: '', status: 'processing', stage: 'Zoekindex en kennisnetwerk opbouwen', error: null, updated_at: '', mine: true },
    { id: 'failed', collection_id: 'personal', document_id: 3, title: 'Mislukt document', filename: 'failed.pdf', folder: '', status: 'failed', stage: 'Mislukt', error: 'Dit bestand bevat geen leesbare tekst.', updated_at: '', mine: true },
    { id: 'ready', collection_id: 'personal', document_id: 4, title: 'Klaar document', filename: 'ready.txt', folder: '', status: 'complete', stage: 'Beschikbaar voor vragen', error: null, updated_at: '', mine: true }
  ], truncated: false
}
const noop = () => {}
function render(value: IngestionStatus, transferCount = 0) {
  return renderToStaticMarkup(<IngestionOverview status={value} transferCount={transferCount} error="" blocked={false} retrying="" onRetry={noop} onRefresh={noop} onCollection={noop} onQuery={noop} />)
}

test('regular collection overview renders queue, work, failures and truthful progress', () => {
  const html = render(status, 2)
  expect(html).toContain('Verwerking</h1>')
  expect(html).toContain('1 van 4 beschikbaar')
  expect(html).toContain('Wachtend document')
  expect(html).toContain('Zoekindex en kennisnetwerk opbouwen')
  expect(html).toContain('Dit bestand bevat geen leesbare tekst.')
  expect(html).toContain('value="1" max="4"')
  expect(html).toContain('Opnieuw proberen')
  expect(html).toContain('Houd dit browservenster open.')
  expect(html).toContain('<summary')
  expect(html).toContain('Beschikbare bestanden (1)')
})

test('read-only collection progress offers no retry mutation', () => {
  const html = render({ ...status, collections: [{ ...status.collections[0], can_write: false }] })
  expect(html).toContain('Dit bestand bevat geen leesbare tekst.')
  expect(html).not.toContain('Opnieuw proberen')
  expect(html).toContain('Collectie bekijken')
  expect(html).toContain('Stel een vraag')
})

test('each report shows real extraction counts and its phase without claiming overall completion', () => {
  const value = { ...status, jobs: [{ ...status.jobs[1], progress: {
    version: 1 as const, phase: 'extracting' as const, current: 12, total: 28, unit: 'fragments' as const,
    started_at: '2026-11-15T12:18:30Z', last_activity_at: '2026-11-15T12:22:00Z', finished_at: null,
    events: [{ phase: 'reading' as const, at: '2026-11-15T12:18:30Z', current: null, total: null, unit: null }]
  } }] }
  const html = render(value)
  expect(html).toContain('Tekstfragmenten analyseren')
  expect(html).toContain('12 van 28 tekstfragmenten')
  expect(html).toContain('value="12" max="28"')
  expect(html).toContain('Lopend document: tekstfragmenten geanalyseerd')
  expect(html).toContain('Verwerkingsdetails')
  expect(html).not.toContain('43%')
})

test('network merge with only a total remains indeterminate and keeps the knowledge-network stage visible', () => {
  const value = { ...status, jobs: [{ ...status.jobs[1], progress: {
    version: 1 as const, phase: 'entities' as const, current: null, total: 603, unit: 'entities' as const,
    started_at: '2026-11-15T12:18:30Z', last_activity_at: '2026-11-15T12:25:00Z', finished_at: null, events: []
  } }] }
  const html = render(value)
  expect(html).toContain('Kennisnetwerk: entiteiten samenvoegen')
  expect(html).toContain('603 entiteiten')
  expect(html).not.toContain('max="603"')
  expect(html).toContain('Laatste activiteit')
})

test('completed report keeps its measured duration rather than continuing a live timer', () => {
  const value = { ...status, jobs: [{ ...status.jobs[3], progress: {
    version: 1 as const, phase: 'complete' as const, current: null, total: null, unit: null,
    started_at: '2026-11-15T12:18:30Z', last_activity_at: '2026-11-15T12:27:40Z',
    finished_at: '2026-11-15T12:27:40Z', events: []
  } }] }
  const html = render(value)
  expect(html).toContain('Verwerkt in 9 min 10 sec')
  expect(html).not.toContain('Laatste activiteit')
})

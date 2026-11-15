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
  expect(html).toContain('Zoekindex opbouwen')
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

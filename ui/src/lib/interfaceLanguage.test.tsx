import { afterEach, expect, test } from 'bun:test'
import { renderToStaticMarkup } from 'react-dom/server'
import i18n from '@/i18n'
import { useSettingsStore } from '@/stores/settings'
import LanguageSelector from '@/components/LanguageSelector'
import IngestionOverview from '@/features/IngestionOverview'
import { phaseLabel, progressCounts } from '@/components/collection/ingestionProgressModel'
import { collectionText, normalizeLanguage, SETTINGS_STORAGE_KEY, translateApiMessage } from './interfaceLanguage'
import type { IngestionStatus } from '@/api/ingestion'

afterEach(() => {
  useSettingsStore.getState().setLanguage('nl')
  void i18n.changeLanguage('nl')
})

test('persisted interface selection survives rehydration without altering answer settings', () => {
  // A fresh runtime reproduces startup, with storage available before Zustand loads.
  const script = `
    const data = new Map();
    const key = 'bron-collections-v3-settings-storage';
    globalThis.localStorage = { getItem: key => data.get(key) ?? null, setItem: (key, value) => data.set(key, value), removeItem: key => data.delete(key) };
    globalThis.document = { documentElement: { lang: '' } };
    data.set(key, JSON.stringify({state: {language: 'en'}, version: 24}));
    const {default:i18n} = await import('./src/i18n.ts');
    const {useSettingsStore:store} = await import('./src/stores/settings.ts');
    const {default:assert} = await import('node:assert/strict');
    assert.equal(store.getState().language,'en');
    assert.equal(i18n.language,'en');
    assert.equal(document.documentElement.lang,'en');
    assert.equal(document.title,'BRON · Explore knowledge');
    const query=JSON.stringify(store.getState().querySettings);
    store.getState().setLanguage('nl');
    assert.equal(JSON.parse(data.get(key)).state.language,'nl');
    assert.equal(document.documentElement.lang,'nl');
    assert.equal(document.title,'BRON · Kennis verkennen');
    store.getState().setLanguage('en');
    assert.equal(JSON.parse(data.get(key)).state.language,'en');
    assert.equal(JSON.stringify(store.getState().querySettings),query);
    const saved=data.get(key);
    store.getState().setLanguage('nl');
    data.set(key,saved);
    await store.persist.rehydrate();
    assert.equal(i18n.language,'en');
    assert.equal(JSON.stringify(store.getState().querySettings),query);
    data.set(key,JSON.stringify({state:{language:'zh',querySettings:JSON.parse(query)},version:23}));
    await store.persist.rehydrate();
    assert.equal(store.getState().language,'nl');
    assert.equal(JSON.stringify(store.getState().querySettings),query);
    console.log('language persistence verified');
  `
  const child = Bun.spawnSync([process.execPath, '--eval', script], { cwd: process.cwd() })
  expect(child.stderr.toString()).toBe('')
  expect(child.exitCode).toBe(0)
  expect(child.stdout.toString()).toContain('language persistence verified')
  useSettingsStore.getState().setLanguage('en')
  const html = renderToStaticMarkup(<LanguageSelector />)
  expect(html).toContain('aria-label="Interface language"')
  expect(html).toContain('value="en" lang="en"')
  expect(html).toContain('not your sources or answers')
  expect(normalizeLanguage('fr')).toBe('nl')
  expect(SETTINGS_STORAGE_KEY).toBe('bron-collections-v3-settings-storage')
  expect(collectionText('Collecties')).toBe('Collections')
})

test('processing labels, counts and retained safe errors switch while source titles stay intact', async () => {
  const noop = () => {}
  const status: IngestionStatus = {
    collections: [{ id: 'c', name: 'Mijn onderzoek', description: '', kind: 'personal', can_write: true, visibility: 'groups', document_count: 0, pending_count: 1, queued_count: 0, running_count: 1, failed_count: 1, total_count: 2 }],
    jobs: [
      { id: 'j', collection_id: 'c', document_id: 1, title: 'Nederlandse brontitel', filename: 'bron.pdf', folder: '', status: 'processing', stage: 'Zoekindex en kennisnetwerk opbouwen', error: null, updated_at: '', mine: true, progress: { version: 1, phase: 'embedding', current: 32, total: 100, unit: 'vectors' } },
      { id: 'f', collection_id: 'c', document_id: 2, title: 'Andere bron', filename: 'andere.pdf', folder: '', status: 'failed', stage: 'Mislukt', error: 'Dit document bevat geen leesbare tekst.', updated_at: '', mine: true }
    ], truncated: false
  }
  const render = () => renderToStaticMarkup(<IngestionOverview status={status} transferCount={0} error="" blocked={false} retrying="" onRetry={noop} onRefresh={noop} onCollection={noop} onQuery={noop} />)
  useSettingsStore.getState().setLanguage('en')
  const english = render()
  expect(english).toContain('Processing</h1>')
  expect(english).toContain('Computing search vectors')
  expect(english).toContain('32 of 100 search vectors')
  expect(english).toContain('value="32" max="100"')
  expect(english).toContain('This document contains no readable text.')
  expect(english).toContain('Nederlandse brontitel')
  expect(english).toContain('Mijn onderzoek')
  expect(translateApiMessage('Unrecognised source content')).toBe('Unrecognised source content')
  useSettingsStore.getState().setLanguage('nl')
  expect(translateApiMessage('This document contains no readable text.')).toBe('Dit document bevat geen leesbare tekst.')
  expect(render()).toContain('32 van 100 zoekvectoren')
  expect(phaseLabel('embedding')).toBe('Zoekvectoren berekenen')
  expect(progressCounts({ total: 0, current: 0, unit: 'vectors' })).toBeNull()
})

test('uncertain completed API work asks for action and exposes retry cost in either language', async () => {
  const noop = () => {}
  const status: IngestionStatus = {
    collections: [{ id: 'c', name: 'Onderzoek', description: '', kind: 'personal', can_write: true, visibility: 'groups', document_count: 0, pending_count: 0, queued_count: 0, running_count: 0, waiting_count: 0, failed_count: 1, total_count: 1 }],
    jobs: [{ id: 'j', collection_id: 'c', document_id: 1, title: 'Nederlandse bron', filename: 'bron.pdf', folder: '', status: 'failed', mode: 'quick', wait_reason: 'uncertain', stage: 'Mislukt', error: 'Een eerdere API-aanvraag is mogelijk uitgevoerd. Opnieuw proberen kan extra API-kosten geven.', updated_at: '', mine: true }],
    truncated: false
  }
  const render = () => renderToStaticMarkup(<IngestionOverview status={status} transferCount={0} error="" blocked={false} retrying="" onRetry={noop} onRefresh={noop} onCollection={noop} onQuery={noop} />)
  await i18n.changeLanguage('en')
  const english = render()
  expect(english).toContain('Action needed')
  expect(english).toContain('Retrying may incur additional API costs')
  expect(english).toContain('Try again')
  expect(english).not.toContain('Waiting to resume')
  expect(english).not.toContain('Next status check')
  await i18n.changeLanguage('nl')
  expect(render()).toContain('Opnieuw proberen kan extra API-kosten geven')
})

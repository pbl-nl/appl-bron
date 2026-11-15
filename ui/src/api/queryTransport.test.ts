import { afterEach, expect, test } from 'bun:test'
import i18next from 'i18next'
import retrieval from '@/locales/retrieval'
import { setDemoMode } from '@/lib/demoSession'

const originalFetch = globalThis.fetch
const originalStorage = Object.getOwnPropertyDescriptor(globalThis, 'localStorage')
afterEach(async () => {
  globalThis.fetch = originalFetch
  setDemoMode(false)
  await i18next.changeLanguage('nl')
  if (originalStorage) Object.defineProperty(globalThis, 'localStorage', originalStorage)
  else Reflect.deleteProperty(globalThis, 'localStorage')
})

async function transport(language: 'nl' | 'en') {
  Object.defineProperty(globalThis, 'localStorage', { configurable: true, value: {
    length: 0, getItem: () => null, setItem: () => {}, removeItem: () => {}, clear: () => {}, key: () => null
  } })
  if (!i18next.isInitialized) await i18next.init({ lng: language, interpolation: { escapeValue: false } })
  for (const locale of ['nl', 'en'] as const) i18next.addResourceBundle(locale, 'retrieval', retrieval[locale], true, true)
  await i18next.changeLanguage(language)
  return import('./lightrag')
}

test('query transport errors follow the current interface language after a switch', async () => {
  const { queryTextStream } = await transport('nl')
  globalThis.fetch = (async () => new Response('', { status: 401 })) as unknown as typeof fetch
  const errors: string[] = []
  await queryTextStream({ query: 'Vraag', mode: 'mix' }, () => {}, error => errors.push(error))
  await i18next.changeLanguage('en')
  await queryTextStream({ query: 'Vraag', mode: 'mix' }, () => {}, error => errors.push(error))
  expect(errors).toEqual(['Log in om een vraag te stellen', 'Sign in to ask a question'])
})

test('English interface leaves streamed answers and source metadata unchanged', async () => {
  const { queryTextStream } = await transport('en')
  const references = [{ id: 'bron-1', title: 'Oorspronkelijk Nederlands rapport', text: 'Een ongewijzigde bronpassage.' }]
  const answer = 'Dit is het oorspronkelijke antwoord.'
  globalThis.fetch = (async () => new Response(
    JSON.stringify({ references }) + '\n' + JSON.stringify({ response: answer }) + '\n',
    { headers: { 'Content-Type': 'application/x-ndjson' } }
  )) as unknown as typeof fetch
  const chunks: string[] = []
  const metadata: unknown[] = []
  const errors: string[] = []
  await queryTextStream({ query: 'Vraag', mode: 'mix' }, chunk => chunks.push(chunk), error => errors.push(error),
    undefined, undefined, undefined, undefined, value => metadata.push(value))
  expect(chunks).toEqual([answer])
  expect(metadata).toEqual([{ references }])
  expect(errors).toEqual([])
})

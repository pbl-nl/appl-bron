import { afterEach, expect, spyOn, test } from 'bun:test'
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

test('fragmentation preserves UTF-8 answers and final source metadata without a trailing newline', async () => {
  const { queryTextStream } = await transport('en')
  const references = [{ id: 'bron-1', title: 'Welzijn in België', text: 'Een ongewijzigde bronpassage.' }]
  const answers = ['De enquête gaat over ', 'welzijn in België. 🔎']
  const bytes = new TextEncoder().encode([
    JSON.stringify({ response: answers[0] }), '',
    JSON.stringify({ response: answers[1] }), JSON.stringify({ references })
  ].join('\n'))
  // One-byte chunks split every multibyte character and JSON boundary; other
  // partitions exercise multiple events arriving together. Outcomes must agree.
  for (const size of [1, 7, bytes.length]) {
    globalThis.fetch = (async () => new Response(new ReadableStream<Uint8Array>({
      start(controller) {
        for (let offset = 0; offset < bytes.length; offset += size) controller.enqueue(bytes.slice(offset, offset + size))
        controller.close()
      }
    }), { headers: { 'Content-Type': 'application/x-ndjson' } })) as unknown as typeof fetch
    const chunks: string[] = []
    const metadata: unknown[] = []
    const errors: string[] = []
    await queryTextStream({ query: 'Vraag', mode: 'mix' }, chunk => chunks.push(chunk), error => errors.push(error),
      undefined, undefined, undefined, undefined, value => metadata.push(value))
    expect(chunks).toEqual(answers)
    expect(metadata).toEqual([{ references }])
    expect(errors).toEqual([])
  }
})

test('a truncated final event reports failure without displaying corrupt answer text', async () => {
  const { queryTextStream } = await transport('en')
  globalThis.fetch = (async () => new Response('{"response":"Volledig deel."}\n{"response":"Afgebroken')) as unknown as typeof fetch
  const chunks: string[] = []
  const errors: string[] = []
  const logged = spyOn(console, 'error').mockImplementation(() => {})
  try {
    await queryTextStream({ query: 'Vraag', mode: 'mix' }, chunk => chunks.push(chunk), error => errors.push(error))
    expect(chunks).toEqual(['Volledig deel.'])
    expect(errors).toEqual([retrieval.en.transport.invalidFinalResponse])
  } finally {
    logged.mockRestore()
  }
})

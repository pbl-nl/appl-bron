import { afterEach, expect, test } from 'bun:test'
import { api } from './collections'

const originalFetch = globalThis.fetch
afterEach(() => { globalThis.fetch = originalFetch })

test('an unresponsive collection request ends with an actionable timeout', async () => {
  let aborted = false
  globalThis.fetch = ((_path: unknown, options: RequestInit) => new Promise((_resolve, reject) => {
    options.signal?.addEventListener('abort', () => {
      aborted = true
      reject(new DOMException('Aborted', 'AbortError'))
    }, { once: true })
  })) as typeof fetch
  // This is the same transport used while the collection form/upload is busy.
  const result = await Promise.race([
    api('/api/collections', { method: 'POST', body: '{}', timeoutMs: 20 })
      .catch((error: Error) => error.message),
    new Promise<string>((resolve) => setTimeout(() => resolve('still waiting'), 150))
  ])
  expect(result).toContain('Geen reactie')
  expect(aborted).toBe(true)
})

test('a cancelled upload aborts its network request', async () => {
  globalThis.fetch = ((_path: unknown, options: RequestInit) => new Promise((_resolve, reject) => {
    options.signal?.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')), { once: true })
  })) as typeof fetch
  const controller = new AbortController()
  const pending = api('/api/collections/example/uploads', { method: 'POST', body: new FormData(), signal: controller.signal })
  controller.abort()
  await expect(pending).rejects.toThrow('afgebroken')
})

test('upload errors preserve the actionable server message', async () => {
  globalThis.fetch = (async () => Response.json({ detail: 'Selecteer maximaal 500 bestanden.' }, { status: 413 })) as unknown as typeof fetch
  await expect(api('/api/collections/example/uploads', { method: 'POST', body: new FormData() }))
    .rejects.toThrow('Selecteer maximaal 500 bestanden.')
})

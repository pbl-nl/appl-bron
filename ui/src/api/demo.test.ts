import { afterEach, describe, expect, test } from 'bun:test'
import { createChat, getDemoUser, loadDemoConfig, saveChatMessages } from './demo'
import { isDemoSessionValid, onDemoSessionInvalidated, setDemoMode } from '@/lib/demoSession'

const originalFetch = globalThis.fetch
afterEach(() => { globalThis.fetch = originalFetch; setDemoMode(false) })

describe('demo access bootstrap and API', () => {
  test('uses the existing app only after an explicit config 404', async () => {
    globalThis.fetch = (async () => new Response('', { status: 404 })) as unknown as typeof fetch
    expect(await loadDemoConfig()).toBeNull()
    globalThis.fetch = (async () => new Response('', { status: 403 })) as unknown as typeof fetch
    await expect(loadDemoConfig()).rejects.toThrow()
    globalThis.fetch = (async () => Response.json({ demo_mode: false })) as unknown as typeof fetch
    await expect(loadDemoConfig()).rejects.toThrow()
  })
  test('sends a cookie-authenticated empty scope without local credentials', async () => {
    let captured!: RequestInit
    globalThis.fetch = (async (_url: unknown, options?: RequestInit) => {
      captured = options!
      return Response.json({ chat: { document_ids: [] } })
    }) as unknown as typeof fetch
    setDemoMode(true)
    expect((await createChat([])).document_ids).toEqual([])
    expect(JSON.parse(captured.body as string)).toEqual({ document_ids: [] })
    expect(captured.credentials).toBe('same-origin')
    expect(new Headers(captured.headers).has('Authorization')).toBe(false)
    expect(new Headers(captured.headers).has('X-API-Key')).toBe(false)
  })
  test('saves all message provenance without changing its source filter', async () => {
    let body: any
    globalThis.fetch = (async (_url: unknown, options?: RequestInit) => {
      body = JSON.parse(options?.body as string)
      return Response.json({ chat: { messages: body.messages } })
    }) as unknown as typeof fetch
    setDemoMode(true)
    const message = { id: 'a', role: 'assistant' as const, content: 'antwoord', document_ids: [1], corpus_version: 'v1', references: [{ evidence_id: 'passage-1' }], run_id: 'run' }
    await saveChatMessages('chat', 7, [message])
    expect(body).toEqual({ revision: 7, messages: [message] })
  })
  test('clears the account session on denial and prevents any further API request', async () => {
    let cleared = 0
    let calls = 0
    setDemoMode(true)
    const unsubscribe = onDemoSessionInvalidated(() => { cleared++ })
    globalThis.fetch = (async () => { calls++; return Response.json({ detail: 'denied' }, { status: 403 }) }) as unknown as typeof fetch
    await expect(getDemoUser()).rejects.toThrow('sessie')
    await expect(createChat()).rejects.toThrow('sessie')
    expect(isDemoSessionValid()).toBe(false)
    expect(cleared).toBe(1)
    expect(calls).toBe(1)
    unsubscribe()
  })
  test('treats an Access HTML login redirect as an expired session', async () => {
    setDemoMode(true)
    globalThis.fetch = (async () => new Response('<html>Login</html>')) as unknown as typeof fetch
    await expect(getDemoUser()).rejects.toThrow('sessie')
    expect(isDemoSessionValid()).toBe(false)
  })
})

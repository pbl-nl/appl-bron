import { describe, expect, test } from 'bun:test'
import { DemoApiError, type PersonalChat } from '@/api/demo'
import { ChatSaveController, upsertChat } from './personalChats'
import type { MessageWithError } from './ChatMessage'

const chat = (): PersonalChat => ({ id: 'chat-a', title: 'Onderzoek', document_ids: null, created_at: '2026-01-01', updated_at: '2026-01-01', revision: 1, message_count: 0, messages: [] })
const user: MessageWithError = { id: 'question', role: 'user', content: 'Hoe is dit onderzocht?', document_ids: [] }
const answer: MessageWithError = { id: 'answer', role: 'assistant', content: 'In een panelonderzoek [1].', document_ids: [4], corpus_version: 'corpus-a', references: [{ reference_id: '1', evidence_id: 'passage-123', pages: [8] }], context_usage: { input_tokens: 22, context_window_tokens: 1000000, estimated: false } }

describe('personal chat persistence', () => {
  test('saves a question before its answer with fresh revisions and complete provenance', async () => {
    const writes: { revision: number; messages: MessageWithError[] }[] = []
    const editor = new ChatSaveController(chat(), () => {}, {
      patch: async () => { throw new Error('unexpected') },
      messages: async (_id, revision, messages) => {
        writes.push({ revision, messages })
        return { ...chat(), revision: revision + 1, messages, message_count: messages.length }
      }
    })
    await editor.write({ messages: [user] })
    await editor.write({ messages: [user, answer] })
    expect(writes).toEqual([{ revision: 1, messages: [user] }, { revision: 2, messages: [user, answer] }])
    expect(editor.chat.messages[1].references).toEqual(answer.references)
    expect(editor.chat.messages[1].context_usage).toEqual(answer.context_usage)
    expect(editor.blocked).toBe(false)
  })
  test('preserves null and empty selections through patches and retry', async () => {
    let fails = true
    const scopes: unknown[] = []
    const editor = new ChatSaveController(chat(), () => {}, {
      patch: async (_id, revision, patch) => {
        scopes.push(patch.document_ids)
        if (fails) throw new Error('offline')
        return { ...chat(), ...patch, revision: revision + 1 }
      }, messages: async () => { throw new Error('unexpected') }
    })
    await expect(editor.write({ patch: { document_ids: [] } })).rejects.toThrow('offline')
    expect(editor.chat.document_ids).toEqual([])
    expect(editor.blocked).toBe(true)
    fails = false
    await editor.retry()
    await editor.write({ patch: { document_ids: null } })
    expect(scopes).toEqual([[], [], null])
    expect(editor.chat.document_ids).toBeNull()
  })
  test('keeps a failed final save and retries the identical draft and revision', async () => {
    let fails = true
    const calls: unknown[] = []
    const editor = new ChatSaveController(chat(), () => {}, {
      patch: async () => { throw new Error('unexpected') },
      messages: async (_id, revision, messages) => {
        calls.push({ revision, messages })
        if (fails) throw new Error('offline')
        return { ...chat(), revision: revision + 1, messages }
      }
    })
    await expect(editor.write({ messages: [user, answer] })).rejects.toThrow('offline')
    await expect(editor.write({ patch: { title: 'other' } })).rejects.toThrow('vorige opslag')
    fails = false
    await editor.retry()
    expect(calls).toEqual([{ revision: 1, messages: [user, answer] }, { revision: 1, messages: [user, answer] }])
  })
  test('never overwrites or retries a 409 revision conflict', async () => {
    let calls = 0
    const editor = new ChatSaveController(chat(), () => {}, {
      patch: async () => { calls++; throw new DemoApiError('ander venster', 409) },
      messages: async () => { throw new Error('unexpected') }
    })
    await expect(editor.write({ patch: { title: 'Mijn titel' } })).rejects.toThrow()
    expect(editor.conflict).toBe(true)
    await expect(editor.retry()).rejects.toThrow('andere venster')
    expect(calls).toBe(1)
    expect(editor.chat.revision).toBe(1)
    expect(editor.pending).toEqual({ patch: { title: 'Mijn titel' } })
  })
  test('serializes writes and clears in-flight account state after logout', async () => {
    let resolve!: (value: PersonalChat) => void
    let updates = 0
    const editor = new ChatSaveController(chat(), () => { updates++ }, {
      patch: async () => { throw new Error('unexpected') },
      messages: () => new Promise(done => { resolve = done })
    })
    const pending = editor.write({ messages: [user] })
    await expect(editor.write({ messages: [user, answer] })).rejects.toThrow('vorige opslag')
    editor.clear()
    resolve({ ...chat(), messages: [user], revision: 2 })
    await expect(pending).rejects.toThrow('sessie is afgesloten')
    expect(editor.chat.messages).toEqual([])
    expect(editor.pending).toBeNull()
    expect(updates).toBe(1)
  })
  test('updates list ordering without duplicating the selected chat', () => {
    expect(upsertChat([chat()], { ...chat(), updated_at: '2026-02-01', revision: 2 })).toHaveLength(1)
  })
})

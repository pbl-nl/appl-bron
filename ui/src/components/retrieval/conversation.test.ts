import { describe, expect, test } from 'bun:test'
import {
  buildConversationHistory,
  contextMeter,
  documentScopeChanged,
  serializeDocumentSelection,
  sourcePanelUrl,
  splitAnswerSources
} from './conversation'
import type { Message } from '@/api/lightrag'

describe('conversation and source boundaries', () => {
  test('retains older turns and the scope in which each answer was generated', () => {
    const turns: Message[] = Array.from({ length: 12 }, (_, i) => ({
      role: i % 2 ? 'assistant' : 'user',
      content: `Beurt ${i}`,
      document_ids: i < 6 ? [1, 2] : [3],
      corpus_version: 'a'
    }))
    expect(buildConversationHistory(turns)).toEqual(turns)
    expect(
      buildConversationHistory([
        ...turns,
        { role: 'assistant', content: '<think>verborgen</think>Antwoord' }
      ]).at(-1)?.content
    ).toBe('Antwoord')
  })
  test('never turns an empty or stale explicit selection into all documents', () => {
    expect(serializeDocumentSelection([], [1, 2])).toEqual([])
    expect(serializeDocumentSelection([88], [1, 2])).toEqual([])
    expect(serializeDocumentSelection(null, [1, 2])).toBeNull()
    expect(serializeDocumentSelection([2, 2, 1], [1, 2])).toEqual([1, 2])
  })
  test('opens only same-origin source viewers in the pane', () => {
    expect(sourcePanelUrl('/bron?bewijs=passage-abc', 'http://127.0.0.1:9636')).toBe(
      '/bron?bewijs=passage-abc&embedded=1'
    )
    expect(
      sourcePanelUrl('https://other.example/bron?bewijs=a', 'http://127.0.0.1:9636')
    ).toBeNull()
    expect(sourcePanelUrl('javascript:alert(1)')).toBeNull()
  })
  test('does not announce a scope change when legacy or explicit all-document scopes are restored', () => {
    expect(documentScopeChanged(undefined, null, [1, 2, 3])).toBe(false)
    expect(documentScopeChanged([3, 1, 2], null, [3, 2, 1])).toBe(false)
    expect(documentScopeChanged(null, [3, 2, 1], [1, 2, 3])).toBe(false)
    expect(documentScopeChanged(undefined, [2], [1, 2, 3])).toBe(true)
    expect(documentScopeChanged(null, [], [1, 2, 3])).toBe(true)
    expect(documentScopeChanged([1], null, [])).toBe(false)
  })
  test('does not invent a context capacity and includes generated output', () => {
    expect(
      contextMeter({
        input_tokens: 123,
        output_tokens: 20,
        context_window_tokens: null,
        estimated: true
      })
    ).toEqual({ tokens: 143, limit: null, percent: null })
    expect(
      contextMeter({
        input_tokens: 100,
        output_tokens: 100,
        context_window_tokens: 1000,
        estimated: false
      }).percent
    ).toBe(20)
  })
  test('keeps inline references while moving the source list into its disclosure', () => {
    expect(
      splitAnswerSources('Claim [1](/bron?bewijs=x).\n\n**Bronpassages**\n- [1](/bron?bewijs=x)')
    ).toEqual({ answer: 'Claim [1](/bron?bewijs=x).\n', sources: '- [1](/bron?bewijs=x)' })
  })
})

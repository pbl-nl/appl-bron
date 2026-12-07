import { describe, expect, test } from 'bun:test'
import en from './en.json'
import nl from './nl.json'

function flatten(value: Record<string, unknown>, prefix = ''): Record<string, string> {
  return Object.fromEntries(Object.entries(value).flatMap(([key, item]) => {
    const path = prefix ? `${prefix}.${key}` : key
    return typeof item === 'string' ? [[path, item]] : Object.entries(flatten(item as Record<string, unknown>, path))
  }))
}

describe('Nederlandse interface', () => {
  const original = flatten(en)
  const translated = flatten(nl)

  test('alle bestaande schermteksten hebben een Nederlandse vertaling', () => {
    expect(Object.keys(translated).sort()).toEqual(Object.keys(original).sort())
    expect(Object.values(translated).every(value => value.trim().length > 0)).toBe(true)
  })

  test('dynamische waarden blijven behouden in vertaalde meldingen', () => {
    for (const key of Object.keys(original)) {
      const placeholders = (value: string) => (value.match(/\{\{.*?\}\}/g) || []).sort()
      expect(placeholders(translated[key])).toEqual(placeholders(original[key]))
    }
  })
})

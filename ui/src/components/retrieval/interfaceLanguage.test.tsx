import { afterEach, expect, test } from 'bun:test'
import { renderToStaticMarkup } from 'react-dom/server'
import '@/i18n'
import { useSettingsStore } from '@/stores/settings'
import retrieval from '@/locales/retrieval'
import { inputSecurityError } from '@/lib/inputSecurity'
import { localizeRetrievalMessage } from '@/lib/retrievalMessages'
import { ChatMessage } from './ChatMessage'
import AnswerProgress from './AnswerProgress'
import AnswerTable from './AnswerTable'
import SCPWelcome from './SCPWelcome'
import ContextMeter from './ContextMeter'
import { sourceViewerLinks } from './SourcePanel'

afterEach(() => useSettingsStore.getState().setLanguage('nl'))

function leaves(value: object, prefix = ''): Record<string, string> {
  return Object.fromEntries(Object.entries(value).flatMap(([key, item]) => {
    const path = prefix ? `${prefix}.${key}` : key
    return typeof item === 'string' ? [[path, item]] : Object.entries(leaves(item, path))
  }))
}

test('retrieval translations preserve all keys and dynamic values in both languages', () => {
  const nl = leaves(retrieval.nl), en = leaves(retrieval.en)
  expect(Object.keys(en).sort()).toEqual(Object.keys(nl).sort())
  for (const key of Object.keys(nl)) {
    expect(en[key].trim().length).toBeGreaterThan(0)
    expect((en[key].match(/\{\{\w+\}\}/g) || []).sort()).toEqual((nl[key].match(/\{\{\w+\}\}/g) || []).sort())
  }
})

test('chat controls switch language while existing answer text and source titles remain original', () => {
  const message = {
    id: 'answer', role: 'assistant' as const, content: 'Dit Nederlandse antwoord blijft precies zo staan.',
    source_coverage: { requested: [], missing: [{ title: 'Oorspronkelijke Nederlandse publicatietitel', pdf_url: '/source.pdf' }] }
  }
  const render = () => renderToStaticMarkup(<ChatMessage message={message} />)
  useSettingsStore.getState().setLanguage('en')
  const english = render()
  expect(english).toContain('Sources')
  expect(english).toContain('Copy answer')
  expect(english).toContain('Unavailable in this search selection')
  expect(english).toContain(message.content)
  expect(english).toContain('Oorspronkelijke Nederlandse publicatietitel')
  useSettingsStore.getState().setLanguage('nl')
  expect(render()).toContain('Antwoord kopiëren')
  expect(render()).toContain(message.content)
})

test('progress uses stable stage identity instead of the server label language', () => {
  const render = () => renderToStaticMarkup(<AnswerProgress progress={{ stage: 'answering', label: 'Antwoord formuleren met bronpassages' }} />)
  useSettingsStore.getState().setLanguage('en')
  expect(render()).toContain('Writing an answer with source passages')
  expect(render()).toContain('Completed steps')
  expect(render()).not.toContain('Antwoord formuleren')
  useSettingsStore.getState().setLanguage('nl')
  expect(render()).toContain('Antwoord formuleren met bronpassages')
})

test('welcome, table and context chrome translate without changing collection names or table data', () => {
  useSettingsStore.getState().setLanguage('en')
  const welcome = renderToStaticMarkup(<SCPWelcome onSelect={() => {}} collectionName="Mijn Nederlandse collectie" selectedCount={2} totalCount={3} />)
  expect(welcome).toContain('What would you like to investigate?')
  expect(welcome).toContain('Mijn Nederlandse collectie')
  expect(welcome).toContain('2 of 3 publications selected')
  const table = renderToStaticMarkup(<AnswerTable><tbody><tr><td>Nederlandse bronwaarde</td></tr></tbody></AnswerTable>)
  expect(table).toContain('Values and source references')
  expect(table).toContain('Nederlandse bronwaarde')
  expect(renderToStaticMarkup(<ContextMeter usage={null} info={null} />)).toContain('Context not yet measured')
})

test('known retained errors retranslate without changing security detection or unknown source text', () => {
  const blocked = inputSecurityError({ query: 'Mail onderzoeker@example.com' })
  expect(blocked).not.toBeNull()
  useSettingsStore.getState().setLanguage('en')
  expect(localizeRetrievalMessage(blocked!)).toBe(retrieval.en.form.sensitive)
  expect(localizeRetrievalMessage(retrieval.nl.form.empty)).toBe(retrieval.en.form.empty)
  expect(localizeRetrievalMessage('Een oorspronkelijke bronzin.')).toBe('Een oorspronkelijke bronzin.')
  useSettingsStore.getState().setLanguage('nl')
  expect(localizeRetrievalMessage(retrieval.en.form.empty)).toBe(retrieval.nl.form.empty)
})

test('source viewer language preserves source scope and removes embedded mode cleanly in new tabs', () => {
  const links = sourceViewerLinks('/bron?embedded=1&bewijs=original&collection_id=scope', 'http://localhost:9636', 'en')
  const embedded = new URL(links.embedded), external = new URL(links.external)
  expect(embedded.searchParams.get('lang')).toBe('en')
  expect(embedded.searchParams.get('embedded')).toBe('1')
  expect(external.pathname).toBe('/bron')
  expect(external.searchParams.has('embedded')).toBe(false)
  expect(external.searchParams.get('bewijs')).toBe('original')
  expect(external.searchParams.get('collection_id')).toBe('scope')
  expect(external.searchParams.get('lang')).toBe('en')
})

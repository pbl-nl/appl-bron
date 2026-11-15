import { expect, test } from 'bun:test'
import { createInstance } from 'i18next'
import { I18nextProvider } from 'react-i18next'
import { renderToStaticMarkup } from 'react-dom/server'
import type { QueryRequest } from '@/api/lightrag'
import { useSettingsStore } from '@/stores/settings'
import en from '@/locales/en.json'
import nl from '@/locales/nl.json'
import settingsHelp from '@/locales/settingsHelp'
import QuerySettings from './QuerySettings'
import { researchResponseType } from '@/pilotDefaults'

async function render(settings: Partial<QueryRequest>, language: 'en' | 'nl' = 'en') {
  const i18n = createInstance()
  await i18n.init({ lng: language, defaultNS: 'translation', resources: {
    en: { translation: en, settingsHelp: settingsHelp.en },
    nl: { translation: nl, settingsHelp: settingsHelp.nl }
  }, interpolation: { escapeValue: false } })
  // Supply the persisted preference snapshot consumed by Zustand during SSR.
  const snapshot = useSettingsStore.getInitialState()
  const initial = snapshot.querySettings
  snapshot.querySettings = { ...initial, retrieval_strategy: 'reranked', ...settings }
  try {
    return renderToStaticMarkup(<I18nextProvider i18n={i18n}><QuerySettings /></I18nextProvider>)
  } finally {
    snapshot.querySettings = initial
  }
}

function help(html: string, id: string) {
  const match = html.match(new RegExp(`<p id="${id}"[^>]*>(.*?)</p>`))
  expect(match).not.toBeNull()
  return match![1]
}

test('source context help changes with the selected option, including the off state', async () => {
  const descriptions = []
  for (const value of ['none', 'metadata', 'structured', 'adaptive'] as const) {
    const html = await render({ context_strategy: value })
    descriptions.push(help(html, 'source-context-help'))
    expect(html).toContain('aria-describedby="source-context-help"')
  }
  expect(new Set(descriptions).size).toBe(4)
  expect(descriptions[0]).toContain('No extra headings')
  expect(descriptions[1]).toContain('Adds headings and dates')
  expect(descriptions[2]).toContain('Retrieves linked passages')
  expect(descriptions[3]).toContain('at most one search round')
})

test('retrieval and planning explanations match the selected route and inactive planning', async () => {
  const graph = await render({ retrieval_strategy: 'graph', planning_strategy: 'original' })
  expect(help(graph, 'retrieval-strategy-help')).toContain('knowledge network')
  expect(help(graph, 'planning-strategy-help')).toContain('only the original question')
  const focused = await render({ retrieval_strategy: 'reranked', planning_strategy: 'standard' })
  expect(help(focused, 'retrieval-strategy-help')).toContain('selects relevant evidence')
  expect(help(focused, 'planning-strategy-help')).toContain('Always adds methods')
  const fused = await render({ retrieval_strategy: 'fused', planning_strategy: 'standard' })
  expect(help(fused, 'retrieval-strategy-help')).toContain('without subquestion planning')
  expect(help(fused, 'planning-strategy-help')).toContain('has no effect')
})

test('language changes settings copy and number formatting but preserves answer instructions', async () => {
  const settings = { evidence_budget: 12000, response_type: researchResponseType, user_prompt: 'Behoud deze eigen instructie.' }
  const english = await render(settings, 'en')
  const dutch = await render(settings, 'nl')
  expect(help(english, 'evidence-budget-help')).toContain('12,000 tokens')
  expect(help(dutch, 'evidence-budget-help')).toContain('12.000 tokens')
  expect(help(english, 'answer-preference-help')).toContain('300 words')
  expect(help(dutch, 'answer-preference-help')).toContain('300 woorden')
  for (const html of [english, dutch]) {
    expect(html).toContain(`value="${researchResponseType}" selected=""`)
    expect(html).toContain('Behoud deze eigen instructie.')
  }
})

test('legacy mode, media and answer format each have selected-value help', async () => {
  const text = await render({ retrieval_strategy: 'legacy', mode: 'local', media_method: 'none', response_type: 'Single Paragraph' })
  const visual = await render({ retrieval_strategy: 'legacy', mode: 'mix', media_method: 'verified', response_type: 'Bullet Points' })
  expect(help(text, 'query-mode-help')).toContain('through concepts')
  expect(help(visual, 'query-mode-help')).toContain('direct text-vector')
  expect(help(text, 'media-method-help')).toContain('without additional')
  expect(help(visual, 'media-method-help')).toContain('original page')
  expect(help(text, 'response-format-help')).toContain('single paragraph')
  expect(help(visual, 'response-format-help')).toContain('bullet points')
})

import { afterEach, expect, test } from 'bun:test'
import { renderToStaticMarkup } from 'react-dom/server'
import { createElement } from 'react'
import IngestionProgress from './IngestionProgress'
import { elapsedTime, progressCounts } from './ingestionProgressModel'
import i18n from '@/i18n'

afterEach(async () => { await i18n.changeLanguage('nl') })

test('duration stops at the terminal timestamp, handles clock skew and omits invalid timestamps', () => {
  const progress = { started_at: '2026-11-15T12:18:30Z', finished_at: '2026-11-15T12:27:40Z' }
  const future = Date.parse('2026-12-01T00:00:00Z')
  expect(elapsedTime('complete', progress, undefined, future)).toBe('9 min 10 sec')
  expect(elapsedTime('failed', progress, undefined, future)).toBe('9 min 10 sec')
  expect(elapsedTime('processing', progress, undefined, Date.parse('2026-11-15T12:18:00Z'))).toBe('0 sec')
  expect(elapsedTime('complete', { started_at: 'bad' }, undefined, future)).toBeNull()
  expect(elapsedTime('complete', { started_at: progress.started_at }, undefined, future)).toBeNull()
  expect(elapsedTime('pending', progress, undefined, future)).toBeNull()
})

test('unknown, inconsistent and empty totals never produce a fabricated percentage', () => {
  expect(progressCounts({ unit: 'fragments', current: 3, total: 0 })).toBeNull()
  expect(progressCounts({ unit: 'fragments', current: 3, total: null })).toBeNull()
  expect(progressCounts({ unit: 'fragments', current: 3, total: 2 })?.current).toBeNull()
  expect(progressCounts({ unit: 'fragments', current: -1, total: 2 })?.current).toBeNull()
  expect(progressCounts({ unit: 'entities', current: null, total: 603 })).toEqual({ current: null, total: 603, text: '603 entiteiten' })
  expect(progressCounts({ unit: 'fragments', current: 0, total: 28 })?.current).toBe(0)
})

test('requeued jobs do not display the progress or timer of a previous attempt', () => {
  const html = renderToStaticMarkup(createElement(IngestionProgress, {
    title: 'Opnieuw geprobeerd', now: Date.parse('2026-11-15T14:00:00Z'),
    job: { status: 'pending', stage: 'In wachtrij', progress: {
      version: 1, phase: 'failed', current: 12, total: 28, unit: 'fragments',
      started_at: '2026-11-15T12:18:30Z', last_activity_at: '2026-11-15T12:27:40Z',
      finished_at: '2026-11-15T12:27:40Z', events: []
    } }
  }))
  expect(html).toContain('In wachtrij')
  expect(html).not.toContain('progress')
  expect(html).not.toContain('Verwerkingsduur')
  expect(html).not.toContain('Verwerkingsdetails')
})

test('waiting retains measured progress and labels a poll time without promising completion', async () => {
  await i18n.changeLanguage('en')
  const html = renderToStaticMarkup(createElement(IngestionProgress, {
    title: 'Nederlandse brontitel', now: Date.parse('2026-11-15T14:00:00Z'),
    job: { status: 'pending', stage: 'Wachten', mode: 'batch', wait_reason: 'batch', next_run_at: '2026-11-15T14:05:00Z', progress: {
      version: 1, phase: 'extracting', current: 12, total: 28, unit: 'fragments',
      started_at: '2026-11-15T12:18:30Z', last_activity_at: '2026-11-15T12:27:40Z', events: []
    } }
  }))
  expect(html).toContain('Waiting for a processing round')
  expect(html).toContain('12 of 28 text fragments')
  expect(html).toContain('value="12" max="28"')
  expect(html).toContain('Next status check:')
  expect(html).toContain('not a completion time')
  expect(html).toContain('Completed steps are saved')
  expect(html).toContain('Last activity')
  expect(html).toContain('Nederlandse brontitel')
  expect(html).not.toContain('Failed')
})

test('capacity waiting with unknown retry time never shows a fabricated schedule', () => {
  const html = renderToStaticMarkup(createElement(IngestionProgress, {
    title: 'Rapport', job: { status: 'pending', stage: 'Wachten', wait_reason: 'capacity', next_run_at: null }
  }))
  expect(html).toContain('Wachten op API-capaciteit')
  expect(html).not.toContain('Opnieuw proberen vanaf')
  expect(html).not.toContain('<progress')
  expect(html).not.toContain('<time')
})

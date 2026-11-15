import { expect, test } from 'bun:test'
import { renderToStaticMarkup } from 'react-dom/server'
import { createElement } from 'react'
import IngestionProgress from './IngestionProgress'
import { elapsedTime, progressCounts } from './ingestionProgressModel'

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

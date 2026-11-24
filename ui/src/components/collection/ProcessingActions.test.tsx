import { afterEach, expect, test } from 'bun:test'
import { renderToStaticMarkup } from 'react-dom/server'
import i18n from '@/i18n'
import ProcessingActions, { processingActions } from './ProcessingActions'
import UploadModeSelector from './UploadModeSelector'
import { uploadForm } from './uploads'

afterEach(async () => { await i18n.changeLanguage('nl') })

test('bulk actions apply to every selected job; completed work cannot be stopped or resumed', () => {
  const waiting = { id: 'a', status: 'pending', mode: 'batch' }
  const stopped = { id: 'b', status: 'cancelled', mode: 'batch' }
  expect(processingActions([])).toEqual([])
  expect(processingActions([waiting, { ...stopped, status: 'complete' }])).toEqual(['delete'])
  expect(processingActions([waiting, stopped])).toEqual(['quick', 'delete'])
  expect(processingActions([stopped])).toEqual(['quick', 'resume', 'delete'])
  expect(processingActions([{ ...stopped, mode: 'quick' }])).toEqual(['resume', 'delete'])
  expect(processingActions([{ ...waiting, status: 'failed' }])).toContain('retry')
})

test('actions have document-specific accessible labels and English explanations', async () => {
  await i18n.changeLanguage('en')
  const html = renderToStaticMarkup(<ProcessingActions collectionId="one" jobs={[{ id: 'job', title: 'Report A', mode: 'batch', status: 'cancelled' }]} onDone={() => {}} />)
  expect(html).toContain('Actions for Report A')
  expect(html).toContain('Continue with Quick')
  expect(html).toContain('Resume processing')
  expect(html).not.toContain('Verwerking hervatten')
})

test('automatic switching is opt-in and Quick uploads never carry a stale price-change deadline', () => {
  expect(uploadForm([], 'batch').has('switch_after_hours')).toBe(false)
  expect(uploadForm([], 'hybrid', '6').get('switch_after_hours')).toBe('6')
  expect(uploadForm([], 'quick', '6').has('switch_after_hours')).toBe(false)
  const html = renderToStaticMarkup(<UploadModeSelector mode="hybrid" onChange={() => {}} capabilities={{ batch: { available: true } }} onSwitchAfterHours={() => {}} />)
  expect(html).toContain('value="" selected=""')
  expect(html).toContain('standaard API-tarief')
  expect(html).toContain('geen gegarandeerde eindtijd')
})

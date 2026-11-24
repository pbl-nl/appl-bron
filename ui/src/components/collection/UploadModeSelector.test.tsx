import { afterEach, expect, test } from 'bun:test'
import { renderToStaticMarkup } from 'react-dom/server'
import i18n from '@/i18n'
import UploadModeSelector from './UploadModeSelector'

afterEach(async () => { await i18n.changeLanguage('nl') })

test('unverified Batch is unavailable with an associated explanation; Quick remains usable', () => {
  const html = renderToStaticMarkup(<UploadModeSelector mode="quick" onChange={() => {}} capabilities={null} />)
  const radios = html.match(/<input[^>]+>/g) || []
  expect(radios).toHaveLength(3)
  const quick = radios.find(input => input.includes('value="quick"'))!
  const batch = radios.find(input => input.includes('value="batch"'))!
  expect(quick).toContain('checked=""')
  expect(quick).not.toContain('disabled')
  expect(batch).toContain('disabled=""')
  expect(radios.find(input => input.includes('value="hybrid"'))).toContain('disabled=""')
  expect(batch).toContain('aria-describedby=')
  expect(html).toContain('Beschikbaarheid controleren')
})

test('selected Batch keeps its choice after availability is lost and explains how to recover', async () => {
  await i18n.changeLanguage('en')
  const html = renderToStaticMarkup(<UploadModeSelector mode="batch" onChange={() => { throw new Error('Must not switch mode') }} capabilities={{ batch: { available: false, reason_code: 'unsupported_provider' } }} />)
  const selected = (html.match(/<input[^>]+>/g) || []).find(input => input.includes('value="batch"'))!
  expect(selected).toContain('checked=""')
  expect(selected).toContain('disabled=""')
  expect(html).toContain('direct OpenAI API connection')
  expect(html).toContain('24-hour window')
  expect(html).toContain('take more than a day')
  expect(html).toContain('Uploading starts immediately')
  expect(html).not.toContain('Wanneer heb je')
})

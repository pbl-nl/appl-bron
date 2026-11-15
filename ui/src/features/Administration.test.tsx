import { expect, test } from 'bun:test'
import { createInstance } from 'i18next'
import { I18nextProvider } from 'react-i18next'
import { renderToStaticMarkup } from 'react-dom/server'
import Administration from './Administration'
import messages from '@/locales/administration'

test('administration follows the interface language when the same view is rendered again', async () => {
  const language = createInstance()
  await language.init({
    lng: 'nl',
    fallbackLng: 'nl',
    resources: { nl: { administration: messages.nl }, en: { administration: messages.en } },
    interpolation: { escapeValue: false }
  })
  const render = () =>
    renderToStaticMarkup(
      <I18nextProvider i18n={language}>
        <Administration onChanged={async () => {}} />
      </I18nextProvider>
    )
  expect(render()).toContain('Beheer &amp; toegang')
  await language.changeLanguage('en')
  const html = render()
  expect(html).toContain('Administration &amp; access')
  expect(html).toContain('Collection permissions')
  expect(html).toContain('Loading administration overview.')
  expect(html).not.toContain('Beheer &amp; toegang')
})

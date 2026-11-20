import { expect, test } from 'bun:test'
import { readFileSync } from 'node:fs'
import { runInNewContext } from 'node:vm'

const html = readFileSync(new URL('../../../backend/static/source-viewer.html', import.meta.url), 'utf8')
const script = html.match(/<script>([\s\S]*?)<\/script>/)![1]

class Element {
  textContent = ''
  hidden = false
  open = false
  alt = ''
  src = ''
  href = ''
  lang = ''
  style = {}
  dataset: Record<string, string | number> = {}
  children: Element[] = []
  attributes: Record<string, string> = {}
  classList = { toggle() {} }
  setAttribute(name: string, value: string) {
    this.attributes[name] = value
  }
  replaceChildren() {
    this.children = []
  }
  append(element: Element) {
    this.children.push(element)
  }
}

async function render(language: string, options: { available?: boolean; pages?: boolean } = {}) {
  const elements = new Map<string, Element>()
  const element = (id: string) => {
    if (!elements.has(id)) elements.set(id, new Element())
    return elements.get(id)!
  }
  const document = {
    title: '',
    documentElement: new Element(),
    getElementById: element,
    querySelector: element,
    querySelectorAll: () => element('pages').children,
    createElement: () => new Element()
  }
  const requests: string[] = []
  await runInNewContext(script, {
    URLSearchParams,
    document,
    location: { search: `?bewijs=original&p=7&lang=${language}` },
    fetch: async (url: string) => {
      requests.push(url)
      return {
        ok: options.available !== false,
        json: async () => ({
          title: 'Nederlandse publicatie',
          text: 'Dit is de oorspronkelijke bronpassage.',
          document: 42,
          granularity: 'passage',
          original_url: '/api/collections/test/files/42',
          original_label: 'Oorspronkelijk bestand downloaden',
          pdf_url: options.pages === false ? null : '/catalogus/pdf/42',
          pages:
            options.pages === false
              ? []
              : [{ page: 7, matched_words: 3, width: 100, height: 100, rectangles: [[1, 2, 3, 4]] }]
        })
      }
    }
  })
  return { document, element, requests }
}

test('source viewer changes its controls while keeping the document and source request unchanged', async () => {
  const nl = await render('nl'),
    en = await render('en')
  expect(nl.element('pages').children[0].textContent).toBe('Pagina 7')
  expect(en.element('pages').children[0].textContent).toBe('Page 7')
  expect(en.element('status').textContent).toBe('PDF page 7 · 3 words located')
  expect(en.element('original').textContent).toBe('Download original file')
  expect(en.document.documentElement.lang).toBe('en')
  expect(en.element('title').textContent).toBe(nl.element('title').textContent)
  expect(en.element('quote').textContent).toBe('Dit is de oorspronkelijke bronpassage.')
  expect(en.element('image').src).toBe('/bronpagina/42/7')
  expect(en.requests).toEqual(nl.requests)
  expect(en.requests).toEqual(['/bewijs/original'])
})

test('source viewer localises no-page guidance and unavailable-source errors', async () => {
  const text = await render('en', { pages: false })
  expect(text.element('note').textContent).toContain('text passage used from your document')
  expect(text.element('quote').textContent).toBe('Dit is de oorspronkelijke bronpassage.')
  const missing = await render('en', { available: false })
  expect(missing.element('title').textContent).toBe('This source passage is unavailable.')
  expect(missing.element('paper').hidden).toBe(true)
})

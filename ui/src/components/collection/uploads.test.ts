import { expect, test } from 'bun:test'
import { prepareUpload, uploadForm } from './uploads'

test('unsupported and empty files are not sent with a folder upload', () => {
  const report = new File(['report text'], 'report.TXT')
  const result = prepareUpload([report, new File(['image'], 'photo.png'), new File([], 'empty.txt')])
  expect(result.files).toEqual([report])
  expect(result.skipped.map((row) => row.reason)).toEqual(['Niet-ondersteund bestandstype', 'Leeg bestand'])
})

test('oversized selections are rejected before reading or transferring files', () => {
  expect(() => prepareUpload({ length: 501 } as ArrayLike<File>)).toThrow('500 bestanden')
  const file = new File(['small'], 'large.pdf')
  Object.defineProperty(file, 'size', { value: 50 * 1024 * 1024 + 1 })
  expect(() => prepareUpload([file])).toThrow('groter dan 50 MB')
})

test('folder-relative names are retained in skipped-file results', () => {
  const file = new File(['image'], 'photo.png')
  Object.defineProperty(file, 'webkitRelativePath', { value: 'onderzoek/figuren/photo.png' })
  expect(prepareUpload([file]).skipped[0].filename).toBe('onderzoek/figuren/photo.png')
})

test('multipart transfer pins the chosen processing mode and retains folder paths', async () => {
  const file = new File(['report text'], 'report.txt')
  Object.defineProperty(file, 'webkitRelativePath', { value: 'onderzoek/rapporten/report.txt' })
  const batch = uploadForm([file], 'batch')
  const quick = uploadForm([file], 'quick')
  expect(batch.get('mode')).toBe('batch')
  expect(quick.get('mode')).toBe('quick')
  expect(batch.getAll('files')).toHaveLength(1)
  const transferred = batch.get('files')
  expect(transferred).toBeInstanceOf(File)
  if (!(transferred instanceof File)) throw new Error('Missing upload file')
  expect(await new Response(batch).text()).toContain('filename="onderzoek/rapporten/report.txt"')
  expect(await transferred.text()).toBe('report text')
})

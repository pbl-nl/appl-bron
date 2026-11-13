import { expect, test } from 'bun:test'
import { prepareUpload } from './uploads'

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

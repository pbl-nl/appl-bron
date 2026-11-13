import type { UploadResult } from '@/api/collections'

const extensions = new Set(['pdf', 'docx', 'txt', 'md', 'csv', 'tsv'])
export function prepareUpload(selection: ArrayLike<File>): { files: File[]; skipped: UploadResult[] } {
  if (selection.length > 500) throw new Error('Selecteer maximaal 500 bestanden per upload.')
  const files: File[] = [], skipped: UploadResult[] = []
  let total = 0
  for (const file of Array.from(selection)) {
    const filename = file.webkitRelativePath || file.name
    if (!extensions.has(file.name.split('.').pop()?.toLowerCase() || '')) {
      skipped.push({ filename, status: 'skipped', reason: 'Niet-ondersteund bestandstype' })
      continue
    }
    if (!file.size) {
      skipped.push({ filename, status: 'skipped', reason: 'Leeg bestand' })
      continue
    }
    if (file.size > 50 * 1024 * 1024) throw new Error(`${file.name} is groter dan 50 MB. Selecteer een kleiner bestand.`)
    total += file.size
    if (total > 500 * 1024 * 1024) throw new Error('Selecteer maximaal 500 MB per upload.')
    files.push(file)
  }
  return { files, skipped }
}

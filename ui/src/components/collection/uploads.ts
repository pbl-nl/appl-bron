import { collectionText as tr } from '@/lib/interfaceLanguage'
import type { UploadResult } from '@/api/collections'
import type { IngestionMode } from '@/api/ingestion'

export function uploadForm(files: File[], mode: IngestionMode, switchAfterHours = '') {
  const form = new FormData()
  form.append('mode', mode)
  if (mode !== 'quick' && switchAfterHours) form.append('switch_after_hours', switchAfterHours)
  for (const file of files) form.append('files', file, file.webkitRelativePath || file.name)
  return form
}

const extensions = new Set(['pdf', 'docx', 'txt', 'md', 'csv', 'tsv'])
export function prepareUpload(selection: ArrayLike<File>): { files: File[]; skipped: UploadResult[] } {
  if (selection.length > 500) throw new Error(tr("Selecteer maximaal 500 bestanden per upload."))
  const files: File[] = [], skipped: UploadResult[] = []
  let total = 0
  for (const file of Array.from(selection)) {
    const filename = file.webkitRelativePath || file.name
    if (!extensions.has(file.name.split('.').pop()?.toLowerCase() || '')) {
      skipped.push({ filename, status: 'skipped', reason: tr("Niet-ondersteund bestandstype") })
      continue
    }
    if (!file.size) {
      skipped.push({ filename, status: 'skipped', reason: tr("Leeg bestand") })
      continue
    }
    if (file.size > 50 * 1024 * 1024) throw new Error(tr('{{filename}} is groter dan 50 MB. Selecteer een kleiner bestand.', { filename: file.name }))
    total += file.size
    if (total > 500 * 1024 * 1024) throw new Error(tr("Selecteer maximaal 500 MB per upload."))
    files.push(file)
  }
  return { files, skipped }
}

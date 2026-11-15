import { useTranslation } from 'react-i18next'
import { Languages } from 'lucide-react'
import { useSettingsStore } from '@/stores/settings'
import { collectionText as tr, normalizeLanguage } from '@/lib/interfaceLanguage'

export default function LanguageSelector() {
  useTranslation('collections')
  const language = useSettingsStore.use.language()
  const setLanguage = useSettingsStore.use.setLanguage()
  return <label className="flex items-center gap-1.5 text-xs" title={tr('Dit verandert alleen de interface, niet je bronnen of antwoorden.')}>
    <Languages className="size-4 shrink-0 text-sky-800" aria-hidden="true" />
    <span className="sr-only">{tr('Interfacetaal')}</span>
    <select aria-label={tr('Interfacetaal')} className="rounded-md border bg-background px-2 py-1.5" value={language}
      onChange={(event) => setLanguage(normalizeLanguage(event.target.value))}>
      <option value="nl" lang="nl">Nederlands</option>
      <option value="en" lang="en">English</option>
    </select>
  </label>
}

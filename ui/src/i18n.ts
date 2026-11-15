import i18n from 'i18next'
import { initReactI18next } from 'react-i18next'
import { useSettingsStore } from '@/stores/settings'
import { normalizeLanguage } from '@/lib/interfaceLanguage'
import en from './locales/en.json'
import nl from './locales/nl.json'
import collections from './locales/collections'
import retrieval from './locales/retrieval'
import settingsHelp from './locales/settingsHelp'
import administration from './locales/administration'

// Reuse the actual persisted application state, including its language migration.
void i18n.use(initReactI18next).init({
  resources: {
    nl: { translation: nl, collections: collections.nl, retrieval: retrieval.nl, settingsHelp: settingsHelp.nl, administration: administration.nl },
    en: { translation: en, collections: collections.en, retrieval: retrieval.en, settingsHelp: settingsHelp.en, administration: administration.en }
  },
  lng: normalizeLanguage(useSettingsStore.getState().language),
  supportedLngs: ['nl', 'en'],
  fallbackLng: 'nl',
  defaultNS: 'translation',
  interpolation: { escapeValue: false },
  returnEmptyString: false,
  returnNull: false
})

function syncDocumentLanguage(language: string) {
  if (typeof document !== 'undefined') {
    const selected = normalizeLanguage(language)
    document.documentElement.lang = selected
    document.title = `BRON · ${collections[selected]['Kennis verkennen']}`
  }
}
syncDocumentLanguage(i18n.language)
i18n.on('languageChanged', syncDocumentLanguage)

useSettingsStore.subscribe((state) => {
  const language = normalizeLanguage(state.language)
  if (i18n.language !== language) void i18n.changeLanguage(language)
})

export default i18n

import i18n from 'i18next'
import collections from '@/locales/collections'

export type InterfaceLanguage = 'nl' | 'en'
export const SETTINGS_STORAGE_KEY = 'bron-collections-v3-settings-storage'
export const normalizeLanguage = (language: unknown): InterfaceLanguage => language === 'en' ? 'en' : 'nl'
export const interfaceLocale = () => normalizeLanguage(i18n.resolvedLanguage || i18n.language) === 'en' ? 'en-GB' : 'nl-NL'

/** Translate interface copy only. Unknown strings (including user/source content) stay unchanged. */
export function collectionText(message: string, values: Record<string, string | number> = {}) {
  const language = normalizeLanguage(i18n.resolvedLanguage || i18n.language)
  const text = collections[language][message] ?? message
  return text.replace(/\{\{(\w+)\}\}/g, (placeholder, key: string) => String(values[key] ?? placeholder))
}

/** Known server messages stay localisable even when already displayed during a language switch. */
export function translateApiMessage(message: string) {
  const source = Object.keys(collections.en).find((key) => collections.en[key] === message) ?? message
  return collectionText(source)
}

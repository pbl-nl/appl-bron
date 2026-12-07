import i18next from 'i18next'
import retrieval from '@/locales/retrieval'
import { translateApiMessage } from './interfaceLanguage'

// Only translate known interface messages; never reinterpret source or answer text.
const keysByMessage = new Map<string, string>()
function register(value: object, prefix = '') {
  for (const [key, item] of Object.entries(value)) {
    const path = prefix ? `${prefix}.${key}` : key
    if (typeof item === 'string' && !item.includes('{{')) keysByMessage.set(item, path)
    else if (item && typeof item === 'object') register(item, path)
  }
}
register(retrieval.nl.form)
register(retrieval.en.form)
const transportKeys = new Map<string, string>()
for (const language of [retrieval.nl.transport, retrieval.en.transport]) {
  for (const [key, value] of Object.entries(language)) transportKeys.set(value, key)
}

export function localizeRetrievalMessage(value: string) {
  const key = keysByMessage.get(value)
  if (key) return i18next.t(`retrieval:form.${key}`, { defaultValue: value })
  const transportKey = transportKeys.get(value)
  return transportKey
    ? i18next.t(`retrieval:transport.${transportKey}`, { defaultValue: value })
    : translateApiMessage(value)
}

import type { ContextInfo, ContextUsage, Message } from '@/api/lightrag'

export function splitAnswerSources(content: string) {
  const match = /\n(?:\*\*Bronpassages\*\*|#{1,3}\s+Bronpassages)\s*\n/i.exec(content)
  return match
    ? {
        answer: content.slice(0, match.index),
        sources: content.slice(match.index + match[0].length)
      }
    : { answer: content, sources: '' }
}

export function answerText(message: Message): string {
  return (message.displayContent ?? message.content)
    .replace(/<think>[\s\S]*?<\/think>/g, '')
    .replace(/<think>[\s\S]*$/g, '')
    .trim()
}

/** Send every usable turn; the server budgets and protects source scope centrally. */
export function buildConversationHistory(messages: (Message & { isError?: boolean })[]): Message[] {
  return messages.flatMap((message) => {
    if (message.isError || !['user', 'assistant'].includes(message.role)) return []
    const content = message.role === 'assistant' ? answerText(message) : message.content
    if (!content.trim()) return []
    return [
      {
        role: message.role,
        content,
        ...(message.document_ids !== undefined ? { document_ids: message.document_ids } : {}),
        ...(message.corpus_version ? { corpus_version: message.corpus_version } : {})
      }
    ]
  })
}

export function selectedDocumentIds(
  selection: number[] | null | undefined,
  available: number[]
): number[] {
  return selection == null
    ? [...new Set(available)].sort((a, b) => a - b)
    : [...new Set(selection)].filter((id) => available.includes(id)).sort((a, b) => a - b)
}

/** Preserve []: no sources must never silently expand into the complete corpus. */
export function serializeDocumentSelection(
  selection: number[] | null,
  available: number[]
): number[] | null {
  return selection === null ? null : selectedDocumentIds(selection, available)
}

/** Legacy conversations predate filters; normalize display semantics without changing request metadata. */
export function documentScopeChanged(
  previous: number[] | null | undefined,
  current: number[] | null,
  available: number[]
): boolean {
  if (!available.length) return false
  return (
    selectedDocumentIds(previous, available).join(',') !==
    selectedDocumentIds(current, available).join(',')
  )
}

export function sourcePanelUrl(href: string, origin = 'http://localhost'): string | null {
  try {
    const url = new URL(href, origin)
    if (url.origin !== origin || !/^\/(?:api\/collections\/[0-9a-f-]{36}\/)?bron$/.test(url.pathname) || !url.search) return null
    url.searchParams.set('embedded', '1')
    return `${url.pathname}${url.search}${url.hash}`
  } catch {
    return null
  }
}

export function contextMeter(usage?: ContextUsage | null, info?: ContextInfo | null) {
  const tokens = usage
    ? (usage.request_total_tokens ?? usage.input_tokens + (usage.output_tokens ?? 0))
    : 0
  const limit = usage?.context_window_tokens ?? info?.context_window_tokens ?? null
  return {
    tokens,
    limit,
    percent: limit && limit > 0 ? Math.min(100, Math.max(0, (tokens / limit) * 100)) : null
  }
}

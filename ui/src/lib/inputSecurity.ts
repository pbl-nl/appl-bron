import rules from '../../../backend/input_security_patterns.json'

export const INPUT_SECURITY_MESSAGE = rules.message
const email = new RegExp(rules.email, 'i')
const apiKeys = rules.api_keys.map((pattern) => new RegExp(pattern, 'i'))

type SubmittedText = {
  query?: string
  user_prompt?: string
  response_type?: string
  conversation_history?: { content: string }[]
}

export function hasSensitiveText(value: unknown): boolean {
  return typeof value === 'string' && (
    (value.includes('@') && email.test(value)) || apiKeys.some((pattern) => pattern.test(value))
  )
}

// Immediate feedback before saving the chat. The server always enforces this too.
export function inputSecurityError(request: SubmittedText): string | null {
  const texts = rules.text_fields.map((field) => request[field as keyof SubmittedText])
  texts.push(...(request.conversation_history || []).map((message) => message.content))
  return texts.some(hasSensitiveText) ? INPUT_SECURITY_MESSAGE : null
}

export function isInputSecurityResponse(value: unknown): boolean {
  return typeof value === 'object' && value !== null &&
    'detail' in value && value.detail === INPUT_SECURITY_MESSAGE
}

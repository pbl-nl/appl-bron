import { describe, expect, test } from 'bun:test'
import cases from '../../../checks/fixtures/input-security-cases.json'
import { hasSensitiveText, inputSecurityError, INPUT_SECURITY_MESSAGE, isInputSecurityResponse } from './inputSecurity'

describe('input security before submitting or saving chat', () => {
  test('recognizes the same synthetic email and API-key cases as the server', () => {
    for (const value of cases.blocked) expect(hasSensitiveText(value)).toBe(true)
    for (const value of cases.allowed) expect(hasSensitiveText(value)).toBe(false)
  })
  test('checks query, extra instructions, answer format and all submitted history', () => {
    for (const field of ['query', 'user_prompt', 'response_type']) {
      expect(inputSecurityError({ query: 'Vat samen', [field]: cases.blocked[0] })).toBe(INPUT_SECURITY_MESSAGE)
    }
    expect(inputSecurityError({ query: 'Vat samen', conversation_history: [{ content: cases.blocked[5] }] })).toBe(INPUT_SECURITY_MESSAGE)
    expect(inputSecurityError({ query: cases.allowed[0], user_prompt: cases.allowed[13] })).toBeNull()
  })
  test('only accepts the exact server security error', () => {
    const expected = 'De automatische beveiligingsinstellingen hebben gedetecteerd dat je mogelijk gevoelige informatie hebt ingevoerd. Check je input en probeer het opnieuw.'
    expect(INPUT_SECURITY_MESSAGE).toBe(expected)
    expect(isInputSecurityResponse({ detail: expected })).toBe(true)
    expect(isInputSecurityResponse({ detail: [{ msg: expected }] })).toBe(false)
    expect(isInputSecurityResponse({ detail: 'Een andere fout' })).toBe(false)
    expect(isInputSecurityResponse(null)).toBe(false)
  })
})

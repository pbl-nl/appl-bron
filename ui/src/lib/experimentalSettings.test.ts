import { describe, expect, test } from 'bun:test'
import { experimentalSettingsOff, normalizeExperimentalSettings } from './experimentalSettings'
import type { QueryRequest } from '@/api/lightrag'

const enabled: Partial<QueryRequest> = {
  metadata_route: 'verified-v1',
  retrieval_strategy: 'reranked', context_strategy: 'adaptive', intent_policy: 'clarify',
  table_passage_policy: 'compact', method_reservation_policy: 'selected-documents-v1',
  temporal_policy: 'research', temporal_cutoff: '2022-12-31', evidence_budget: 18000, document_ids: [2]
}

describe('experimental preference compatibility', () => {
  test('new options are off for existing users and chosen values survive persistence', () => {
    const old = normalizeExperimentalSettings({ retrieval_strategy: 'reranked' as const })
    expect(old).toMatchObject({ intent_policy: 'current', temporal_policy: 'current',
      table_passage_policy: 'current', method_reservation_policy: 'current', metadata_route: 'off' })
    expect(normalizeExperimentalSettings(JSON.parse(JSON.stringify(enabled)))).toEqual(enabled)
  })
  test('changing route clears incompatible hidden options without changing source selection', () => {
    const legacy = normalizeExperimentalSettings({ ...enabled, retrieval_strategy: 'legacy' as const })
    expect(legacy).toMatchObject(experimentalSettingsOff)
    expect(legacy.document_ids).toEqual([2])
    const input = { ...enabled, retrieval_strategy: 'fused' as const }
    const before = structuredClone(input)
    const fused = normalizeExperimentalSettings(input)
    expect(fused.intent_policy).toBe('current')
    expect(fused.table_passage_policy).toBe('compact')
    expect(input).toEqual(before)
  })
  test('context off clears date filtering; resetting experiments keeps unrelated preferences', () => {
    const noContext = normalizeExperimentalSettings({ ...enabled, context_strategy: 'none' as const })
    expect(noContext.temporal_policy).toBe('current')
    expect(noContext.temporal_cutoff).toBeNull()
    expect(noContext.intent_policy).toBe('clarify')
    const reset = normalizeExperimentalSettings({ ...enabled, ...experimentalSettingsOff })
    expect(reset).toMatchObject(experimentalSettingsOff)
    expect(reset.evidence_budget).toBe(18000)
    expect(reset.document_ids).toEqual([2])
  })
})

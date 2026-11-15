import type { QueryRequest } from '@/api/lightrag'

export const experimentalSettingsOff: Partial<QueryRequest> = {
  metadata_route: 'off',
  intent_policy: 'current',
  table_passage_policy: 'current',
  method_reservation_policy: 'current',
  temporal_policy: 'current',
  context_strategy: 'none',
  temporal_cutoff: null,
  context_vector_strategy: 'none'
}

// Used for both edits and restored preferences: hidden options must not survive
// a switch to a route that cannot execute them.
export function normalizeExperimentalSettings<T extends Partial<QueryRequest>>(settings: T): T {
  const next = { ...settings }
  next.metadata_route = next.metadata_route === 'verified-v1' ? 'verified-v1' : 'off'
  next.intent_policy ??= 'current'
  next.table_passage_policy ??= 'current'
  next.method_reservation_policy ??= 'current'
  next.temporal_policy ??= 'current'
  if (!next.retrieval_strategy || next.retrieval_strategy === 'legacy') {
    Object.assign(next, experimentalSettingsOff)
  } else {
    if (next.retrieval_strategy === 'fused') next.intent_policy = 'current'
    if (!next.context_strategy || next.context_strategy === 'none') {
      next.temporal_policy = 'current'
      next.temporal_cutoff = null
      next.context_vector_strategy = 'none'
    }
  }
  return next
}

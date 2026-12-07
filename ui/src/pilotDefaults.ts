import type { QueryRequest } from '@/api/lightrag'

// Tested profile: checks/realistic-evaluation/deployment.json
export const pilotDefaults: Partial<QueryRequest> = {
  "metadata_route": "off",
  "use_paths": true,
  "mode": "mix",
  "top_k": 40,
  "chunk_top_k": 20,
  "max_entity_tokens": 6000,
  "max_relation_tokens": 8000,
  "max_total_tokens": 24000,
  "enable_rerank": false,
  "include_references": true,
  "reasoning_effort": "low",
  "media_budget": 6000,
  "response_type": "Een volledig Nederlands antwoord van ongeveer 300 woorden; behoud alle gevraagde tabelcellen en methodedetails.",
  "user_prompt": "Antwoord met bronverwijzingen. Onderscheid gemeten bevindingen, samenhang, beleidsopties en eigen synthese. Meld ontbrekende informatie.",
  "media_method": "structured",
  "path_settings": {
    "max_hops": 4,
    "max_paths": 24,
    "max_seeds": 8,
    "alpha": 0.9,
    "threshold": 0.1,
    "budget": 10000
  },
  "retrieval_strategy": "reranked",
  "evidence_budget": 24000
}

export const researchResponseType = "Een volledig Nederlands antwoord van ongeveer 300 woorden; behoud alle gevraagde tabelcellen en methodedetails."

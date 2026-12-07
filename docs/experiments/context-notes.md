# Context and researcher experiments: existing-results overview

This file supports `context-rows.json` (34 rows). Only local, existing research artifacts were read; no model or embedding calls, new benchmarks or downloads were performed.

## Scope and current status

- The current v3.5 interface retains metadata, structured/adaptive, clarify, compact tables, selected-document method reservation and research temporal interpretation as opt-ins. See the current UI (local archive record) and normalization/defaults (local archive record).
- Bounded queries, family fusion, planner bypass, aliases and bounded history remain model/API options in pilot_queries.py (local archive record); they were not the selected default combination.
- Context-vector fields/code still exist, but the current collection API rejects non-`none` contextual-vector strategies with HTTP 422: backend/app.py (local archive record). Historically installed as an option therefore does not mean available for current database collections.
- Formatting/outline/proportion prototypes are not active v3.5 features. RESEARCH_HISTORY.md (local archive record) takes precedence over older progress notes for their current status.
- Later sections of the workflow STATUS (local archive record) about installation on 29 October supersede earlier “not deployed” wording. Statements that the broader research work and reserved workflow evaluation were unfinished describe that earlier workflow phase, not the final pilot. The combined overview separately covers the subsequently completed 29 October pilot of 24 reserved questions ×3 arms.
- M4 generated context notes and S2 rechunking are included as untested, so the final table does not imply that every idea has measured results.

## How the figures were combined

All outcomes are aggregated by feature and existing trial, not by individual question. Different scales remain separate: correct/supported answers, visible or selected anchors, source spans, action choices and functional tests.

The final structured sets remain distinct: 212 existing questions, 60 targeted development and 60 originally reserved. Together 275/332 → 278/332 supported after recovery. The own/DocBench/GraphRAG breakdown is in the primary report (local archive record): 19/22 → 19/22, 56/70 → 61/70, 91/120 → 91/120. The final reserved gain follows one unchanged HTTP-520 retry; first-attempt supported completion remains 53/60 in both arms. Two earlier regression questions had malformed JSON and were retried unchanged.

The 12-component pilot and earlier pilot-v2 share questions; the 18-targeted pilot is a development subset, and the repeated 18 are not new independent questions. None of those sets is added to the 332. Component-v4 corrects seven answer reviews that previously lacked calculation audit data; v3 is not used as an additional valid score. Corrected component data (local archive record), repeat overview (local archive record).

The new workflow questions differ from that older targeted set. Development has 24 questions per arm; two execution failures share one cached malformed JSON response. The primary supported score is therefore 17/24 versus 16/24; 23 complete pairs are not 24 successful requests. Later JSON recovery does not replace those failures. The 12 targeted temporal questions are part of the expanded 24, not an additional independent benchmark.

The correct denominator for temporal two-turn workflows is 12: only 8 supported on both turns, 3 known first-turn failures, 1 missing first-turn grade. “12/12 supported follow-ups” must not replace this. Workflow accounting (local archive record).

## Cost definitions

- Complete request: recorded LLM input + output for the available planning/selection/calculation/generation/review stages. Existing exact-response cache reuse counts as logical request usage, not fresh execution.
- “Fresh” counts newly measured provider responses actually obtained in the trial. Zero fresh LLM tokens for historical adaptive means reuse of structured, not a free independent question.
- Retrieval input, selector input/output, evidence-context length, planner-only and review-only usage are explicitly not complete-request costs.
- One-time contextual-index costs are separate: 1,002,137 +246,216 embedding input tokens. New workflow corpus construction also used 726,764 embedding input tokens for 190 development chunks and 425 reserved chunks; this is shared research infrastructure, not the marginal effect of one feature.
- Model-evaluator costs are not end-user request costs. For example, 105,521 fresh evaluator tokens for temporal sequential grading remain outside the 112,148.58 mean workflow tokens.
- Missing provider usage on failures remains unknown. The ledger retains reservations but does not provide a guaranteed invoice cap; embeddings and hidden embedding retries remain separate.
- Rounding: where available, JSON summaries provide mean input + output; historical reports round some means to whole tokens. Percentages are correspondingly shown to approximately two decimals.

## No causal claims for combinations or identical input

The adaptive component arms combine adaptive with bounded queries/family fusion; “fast” combines planner bypass with adaptive/family. The complete structured finalist combines metadata, lexical search and dependency logic. Their effects are not fully isolated.

The bounded-history pilot had short prompts identical to structured. The first font trial had zero matching packets and identical cached input. The ratio focused-v2 arms share one provider response. The historical adaptive answer is identical to structured through cache reuse. These observations are not counted as independent quality gains.

Conditional handoff compares fresh reviews on the same draft and source context. Conditional history changes history synthetically after earlier stages; the “complete” 52k-token comparison is a replay cost estimate, not an executed complete pipeline for the changed dialogue.

## Remaining uncertainties

1. No independent broad quality evaluation of every current opt-in combination; installation validation with zero calls is functional.
2. No new final-answer run for repaired style-retrieval-v3, and no measured downstream answer gain from outline-metadata-v3.
3. No isolated final-answer score for lexical/family fusion/source-identity envelope; no measured hybrid contextual-vector arm.
4. No proven complete-request saving for the compact intent prompt or focused calculation, despite lower stage costs.
5. Source/model audits cover selected development cases, not a representative user study. Model grades sometimes change on identical answers.
6. Method reservation saves approximately 9%, but loss of useful caveats in one fresh answer leaves answer-coverage non-inferiority unproven.
7. Strict-cutoff checks demonstrate recognized scope enforcement; natural-language date interpretation/complete revision history is not universally solved.
8. Missing source geometry, footnote binding, qualitative perspectives and recognized versus actual section coverage remain open.

All rows contain concrete repository-relative source references. Main sources are the final context report (local archive record), the workflow ledger (local archive record), their JSON summaries/audits and the current research overview (local archive record).


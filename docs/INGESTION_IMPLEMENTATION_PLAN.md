# Ingestion implementation proposal

Status: implemented for BRON 4.3.0 on `feature/reliable-ingestion`; release verification below. Baseline: BRON 4.2.0. Updated: 15 November 2026.

T1-T6 are implemented and exercised through deterministic SDK, PostgreSQL, LightRAG and real worker-process checks. T7 includes bilingual desktop/mobile review, recovery/migration checks and release packaging. Live chat/embedding connection tests, two tiny Quick uploads and a correctly sourced answer passed through the restarted local application. OpenAI completed the first embedding/extraction batches and BRON submitted the dependent round. Full Batch-report completion and representative throughput remain separate validation. See [release evidence](RELEASE_CHECKS.md) and [operating guide](INGESTION.md).

## Outcome

Reports process reliably while chat stays responsive. Users choose how urgently they need an upload, understand why work is waiting, and can resume after interruptions. Improve throughput within provider capacity; measure gains before claiming them.

Baseline findings: `provider.py` had no shared rate controller and disabled SDK retries. `ingestion.py` serialized whole reports because LightRAG 1.4.9.3 has process-global state; its temporary work was discarded after an attempt. Rate limiting remains a hypothesis to measure, not an established explanation for all ingestion delays.

## Product contract

Put a compact two-option selector above the existing file/folder upload controls. Keep the current visual language and update the explanation immediately when the choice changes.

| Choice | Route | Explanation |
| --- | --- | --- |
| Quick / Snel (default) | Regular API | Process as soon as capacity is available. Standard API pricing. |
| Can wait / Kan wachten | Batch API | Lower API cost. Each batch has a 24-hour processing window; a report can require several batches. |

File transfer begins immediately in both modes. The choice applies to that upload, including folder imports, and persists through retries. Existing jobs remain Quick. Initially support Batch only for verified OpenAI endpoints/models with the necessary permissions; disable the option with a useful explanation elsewhere. Never silently change processing mode, provider, model or price tier.

Use the existing report cards: preparation, processing, waiting for capacity, waiting for a batch, saving, available, or action needed. Show measured stage progress, last real activity and a retry time when known. Waiting is visually distinct from failure; do not invent completion percentages or ETAs. Distinguish the next status check from a promised finish time. Translate controls and messages into Dutch/English without changing source or answer language. Provide keyboard access, screen-reader labels and status text that does not depend on colour.

## Design decisions

- Put shared pacing, retry classification and usage accounting behind one `ProviderGateway` module used by ingestion, queries, embeddings and connection checks. Keep the caller interface small; inject the clock and transport for deterministic tests.
- Use PostgreSQL for cross-process capacity reservations and durable work. Account for organisation/project/model quota groups, including shared model limits. Separate credentials can share capacity without sharing document content or results. Use configured quota groups when provider identity cannot be established; do not pretend an API key reveals its organisation.
- Keep durable job phase, wait reason and `next_run_at` separate from a worker lease. Never hold a database transaction or LightRAG worker while waiting for an external batch. Preserve existing access checks and atomic document publication.
- Keep regular and Batch execution behind adapters to the same extraction contract. Pin model/settings/prompt versions and document hashes for reusable results. Credentials remain encrypted and scoped; changed or revoked credentials require explicit recovery rather than silent substitution.
- Maintain the existing chunking, prompts, embeddings and source attribution. Batch is an execution choice, not a lower-quality indexing mode.

## Tasks, in dependency order

| Task | Implementation | Acceptance criterion |
| --- | --- | --- |
| T1. Baseline and stage contract | Instrument provider time, queue time, 429 reasons, tokens and retries. Map LightRAG extraction, follow-up extraction, merge/summarisation and vector stages. Prove staged execution on an offline fixture before committing to the Batch adapter. | Identify the actual limiting stage. Replayed model responses preserve the fixture's graph, vectors and source IDs. If upstream stage separation cannot preserve behaviour, revise this design before T4. |
| T2. Shared capacity and retries | Reserve requests/tokens atomically before sending. Use provider headers, conservative headroom and paced dispatch. Give chat priority with bounded fairness for reports. Share cooldowns; honour Retry-After, back off with jitter, bound retries and classify permanent errors separately. | Concurrent processes respect the configured aggregate budget. Throttling defers work without using document failure attempts; credit/authentication errors become actionable. No nested retry multiplication or database locks held during network calls. |
| T3. Durable recovery | Add job mode, stage, scheduling fields and completed-request records through additive migrations. Save extraction and successful model/vector results. Resume only missing work; record usage once per known provider result and retain uncertain outcomes honestly. | Restart during processing resumes verified work without repeating completed requests or publishing partial indexes. Old installations/jobs migrate to Quick. Changed inputs invalidate checkpoints; document deletion removes retained work and prevents late publication. |
| T4. Batch execution | Group ready requests by credential context, endpoint, model and stage. Persist submission intent/IDs, poll with backoff, match custom IDs, reconcile ambiguous submissions and handle partial/expired results. Respect Batch queue limits and submit dependent stages only when ready. | Out-of-order results, partial failures, restart, deletion and uncertain submission responses recover without blindly resubmitting whole batches. Local shutdown leaves submitted work recoverable; later stages continue after BRON restarts. Successful results remain reusable. |
| T5. Upload and progress experience | Wire mode through both upload routes and the saved job contract. Extend progress projections, collection totals, retry actions and translations. Expose the selector only when its route works end to end. | Both languages work on desktop/mobile. Waiting reports retain progress and do not look failed or stuck. Retries preserve mode; unsupported providers explain availability. Existing collection/query flows remain usable. |
| T6. Controlled parallelism | Run two isolated ingestion processes under the launcher, sharing T2's controller. Preserve job ownership, worker leases and document-scoped storage. Add clean shutdown and crash recovery. | Two reports can advance without LightRAG skipping a workspace; simultaneous chat remains usable. No duplicate publication or orphaned child processes. Increase concurrency only when measurements show benefit. |
| T7. Release verification | Exercise integrated recovery and rate-limit scenarios, then compare representative reports against the baseline. Update user/admin/performance documentation and release checks; package source and built UI only. | Migration, source attribution, index completeness, NL/EN UI and Windows launch/stop pass. Report observed throughput, first-report readiness, chat latency, throttling and cost; distinguish simulated evidence from live measurements. |

Primary code locations: `backend/provider.py`, `provider_settings.py`, `ingestion.py`, `schema.sql`, `store.py`, `app.py`, `ingestion_progress.py`, `ingestion_status.py`; `ui/src/features/CollectionsApp.tsx`, `ui/src/api/collections.ts`, `ui/src/components/collection/`; `scripts/local_starter.py`. Add focused modules at these seams instead of duplicating provider logic or expanding one orchestration file indefinitely.

## Delivery and verification

Deliver three reviewable increments: **T1-T3 reliable Quick ingestion**, **T4-T5 complete Batch upload flow**, then **T6-T7 measured parallelism and release**. Maintain runnable vertical slices; no inactive toggle or half-working Batch path in a release. Feature controls may stop new Batch submissions but must keep recovery of existing submissions available.

Test through the new module interfaces with a fake provider and clock, plus real PostgreSQL coordination tests. Extend existing ingestion/concurrency/progress/provider checks rather than duplicate them. Cover mixed chat/uploads, sustained throttling, missing headers, exhausted credit, partial results and restarts. A controlled live comparison follows offline correctness checks; promise no speed multiplier in advance.

Scope limits: coordination covers processes sharing this database. Other applications or installations using the same provider quota need assigned capacity or a shared coordinator. V1 excludes cross-installation orchestration, arbitrary compatible-provider Batch support and changing mode after submission. These are not prerequisites for a polished local release.

Provider references: [rate limits](https://developers.openai.com/api/docs/guides/rate-limits), [Batch workflow](https://developers.openai.com/api/docs/guides/batch), [Batch creation](https://developers.openai.com/api/reference/resources/batches/methods/create). Recheck these contracts during implementation.

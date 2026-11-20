# BRON hosting and multi-user readiness review

> Historical review dated 10 November 2026. This is not the current v4 setup guide; see [Getting started](GETTING_STARTED.md), [changelog](../CHANGELOG.md) and [release checks](RELEASE_CHECKS.md).


Reviewed on 10 November 2026. Scope: the active BRON 3.5 checkout, commit `0a8e33b8cc025203010ad0ccf8c2b2b3456fb582`, including its current working tree. The parent BRON directory contains older application versions and is not the deployment source. Existing README and getting-started changes were preserved. No application code, production configuration, user data, or real provider credentials were changed.

**Decision: suitable for a hosting-partner staging deployment after the issues below are addressed; not yet demonstrated ready for an unrestricted 100-user production rollout.** Most container and multi-user foundations already exist. The largest gaps are enforceable spending controls, a reproducible and tested Linux image, operational recovery/monitoring, and realistic performance evidence. One hundred accounts is a reasonable target; 10–20 simultaneous answers remains a workload to benchmark.

## What is already present

| Area | Current implementation | Evidence |
| --- | --- | --- |
| Container packaging | Python Dockerfile, Compose, restricted build context, non-root UID 10001, read-only application filesystem, dropped capabilities, restart policies, image health check | [Dockerfile](../Dockerfile), [Compose](../compose.yaml), [.dockerignore](../.dockerignore) |
| Durable data | PostgreSQL plus a separate original-file/application volume; documented database, file and encryption-key restoration | [Schema](../backend/schema.sql), [deployment guide](DEPLOYMENT.md) |
| Authentication | Signed Cloudflare Access JWT verification, fixed issuer/audience, expiry and SCP email restriction; anonymous API requests rejected | [identity verification](../backend/access_auth.py) |
| Authorization | Personal collections restricted to their owner, organization collections controlled by roles/groups, source and graph routes scoped to collections; administrators do not get application-level access to another user's private collection | [access policy](../backend/access.py), [API](../backend/app.py) |
| Chats | Owner-scoped storage and optimistic revisions; stale saves receive 409; collection access is checked again | [chat persistence](../backend/store.py) |
| Provider keys | One encrypted personal credential per user, masked display, replace/delete, organization-key fallback, fresh provider client for each operation | [credential storage](../backend/store.py), [provider](../backend/provider.py) |
| Usage | Per-user monthly input, output, cached and unknown token counts, including embeddings and document processing | [usage storage](../backend/store.py), [settings UI](../ui/src/features/CollectionsApp.tsx) |
| Admission | PostgreSQL-backed leases enforce 20 total queries and 2 per user by default, across application instances | [query slots](../backend/store.py) |
| Ingestion | Persisted jobs, leases/heartbeats, two global processing slots by default, bounded attempts and transactional index commit | [ingestion](../backend/ingestion.py) |

These are substantive foundations to retain. PostgreSQL already provides the shared state needed for this scale; a new broker, Kubernetes, or a separate vector database is not a prerequisite.

## Findings to address before production

Priority 1 means a production gate. Priority 2 means a pilot limitation to resolve or explicitly accept with the hosting partner.

| Priority | Finding and practical consequence | Required change |
| --- | --- | --- |
| 1 | **No enforceable per-user or organization spending allowance.** Usage is recorded after provider calls. `request_token_limit` defaults to 120,000 but is client-selectable up to 1,000,000; it is a request-local LLM token guard, not a monthly monetary limit. It does not govern all ingestion/embedding expenditure. | Put durable monetary reservations before every billable call, with user and organization limits, bounded outputs, rate limits, alerts and settlement. Set any policy ceiling server-side. |
| 1 | **Docker has not been built or run in this review.** Docker is unavailable on this workstation. The image copies `webui/`, which Git excludes, so a fresh checkout requires a separate UI build first. Python dependencies use broad ranges and base images use mutable tags. | Build the UI from the lockfile in CI or a Docker build stage; lock Python dependencies, pin approved image digests, build/test Linux images, scan dependencies and publish an immutable release to a registry. Retain an update process for pinned dependencies. |
| 1 | **Upload storage limits disagree.** The API accepts 500 MB batches but Compose provides only 256 MB of `/tmp`. Starlette spools multipart files to temporary storage before the upload handler copies them into `var/uploads`; accepted batches or concurrent uploads can exhaust that shared temporary filesystem. | Stream/chunk uploads or provide a bounded disk-backed spool, plus aggregate concurrency/storage quotas. Align browser, app, proxy and host limits. Do not simply enlarge RAM-backed temporary storage without accounting for total memory. |
| 1 | **The supplied fresh Compose deployment runs the app as the database bootstrap superuser.** `POSTGRES_USER=bron` is also the application's database login. | Separate database initialization/migration privileges from a restricted runtime role. Startup currently performs DDL/extension creation, so introduce a deployment migration step as part of this change. Inspect actual grants for restored/managed databases. |
| 1 | **Queued uploads do not pin the payer.** Jobs store a user ID, but resolve that user's current key only when processing begins. Deleting a personal key before execution switches resolution to the organization key if one exists. Replacing a key changes which credential funds queued work. | Persist the intended billing account and credential identity/version when the job is admitted; explicitly cancel or reauthorize pending jobs on key removal/rotation. Make organization funding an explicit policy. |
| 1 | **Recovery and production visibility are documented or partial, not delivered as an operational service.** The health endpoint only checks PostgreSQL; no metric/exporter or automated off-host backup setup is included. | Agree backup frequency, retention, recovery time/data-loss targets, monitoring ownership and alerts. Prove a database + files + encryption-key restore. Monitor worker heartbeat, queue age, provider errors, disk, memory, DB pool waits and answer latency. |
| 2 | **Interactive requests and ingestion share an app process.** Parsing is partly offloaded, but file copies, some hashing/JSON work and retrieval loops remain synchronous. Twenty query slots do not constrain total provider calls from queries plus ingestion. | Add a separately supervised worker entry point using the existing PostgreSQL job queue. Give it separate CPU/memory and provider quotas; bound any retry/backoff and preserve spending reservations. |
| 2 | **Search cost grows with the collection.** Full snapshots are cached for only eight collections; each question builds new lexical/retrieval structures. The default PostgreSQL setup fetches vectors into Python and ranks exactly. Installing pgvector still uses an exact distance query; no ANN index is created. | Profile shared and private collections, cache immutable indexes by collection revision, move expensive work away from the event loop, and introduce indexed retrieval only when corpus size and query plans justify it. Retest filtered recall when changing search. |
| 2 | **Usage cannot reliably distinguish credential versions or all pipeline stages.** The events table has no credential ID/version, provider request ID, price snapshot or monetary amount. `backend/pipeline/request_limits.py` removes `request_stage` before forwarding to `Provider`, so wrapped planning/generation/review calls reach the persistent ledger as generic `llm`. | Preserve stage labels and use one authoritative usage/cost ledger with provider request IDs, credential identity, idempotent settlement, status and versioned prices. |
| 2 | **Data lifecycle is incomplete.** The API deletes chats, but has no document/collection deletion or job-cancellation route. Full question, history, evidence, prompts and answers are also saved in per-user audit files, with no retention cleanup. Deleting a chat does not remove those files. | Define archive/delete/export/offboarding and retention behavior for database rows, originals, vectors, graph records, audit traces, caches and backups. Limit detailed traces in production and document who can access them. |
| 2 | **Deployment interruption can lose a generated result or leave uncertain spend.** The browser saves messages separately from generating an answer; query results are written to audit files rather than committed directly to the chat. Graceful stop is 45 seconds, while individual provider calls can take 180 seconds and pipelines contain several calls. | Give operations durable IDs and server-side result persistence, support reconnect/recovery, and drain active requests on deploy. Set an overall deadline and preserve unknown-cost reservations if a call is interrupted. |

Supporting locations: [request limits](../backend/pipeline/pilot_queries.py#L62), [reservation wrapper](../backend/pipeline/request_limits.py#L55), [uploads](../backend/app.py#L204), [temporary filesystem](../compose.yaml#L42), [credential lookup](../backend/store.py#L104), [job processing](../backend/ingestion.py#L129), [vector ranking](../backend/runtime.py#L76), [snapshot cache](../backend/runtime.py#L103), [per-question retrieval construction](../backend/pipeline/evidence_retrieval.py#L173), [audit writes](../backend/pipeline/pilot_queries.py#L216), [usage schema](../backend/schema.sql#L38).

The image reproducibility recommendations follow [Docker's build guidance](https://docs.docker.com/build/building/best-practices/). The bootstrap privilege behavior is specified by the [official PostgreSQL image](https://hub.docker.com/_/postgres#environment-variables). Full supporting research is in [the primary-source note](HOSTING_PRIMARY_SOURCES_2026-11-10.md).

## Capacity for 100 accounts and 10–20 simultaneous users

**Account count is not the limiting factor.** Authentication, permissions, chats and token-event storage fit a small PostgreSQL-backed service. The remaining variables are questions per minute, model latency/token quotas, collection size, number of distinct active collections, and upload/indexing activity.

The extra synthetic probe successfully registered 100 accounts, held 20 query slots across two Store instances, rejected the twenty-first request, enforced two slots per user, cleaned leases, and ran 20 mock provider clients with isolated credentials and usage. This verifies shared admission and bookkeeping, not end-to-end retrieval throughput or response times.

The current behavior at capacity is a 429 response and a ten-second retry hint. There is no fair interactive queue or waiting-position display. A 20-slot setting is a configured ceiling, not evidence that twenty heavy questions complete acceptably.

**Initial staging estimate:** 4 vCPU, 16 GB RAM and 100 GB SSD for a small corpus is a sensible starting experiment, consistent with the existing deployment guide. Use 8 vCPU/32 GB if substantial parsing/indexing overlaps interactive use, then right-size from measurements. These are provisional allocations, not measured requirements or a production guarantee. No GPU is required for the current external-provider architecture. Storage must be sized from originals, derived indexes, audit traces, temporary files and backups; neither 100 users nor 100 GB establishes enough capacity by itself.

Provider demand can dominate host sizing. As an illustrative calculation, if 20 active users each start one question per minute, and a question consumes 50,000 aggregate tokens across four LLM calls, demand is about 1,000,000 tokens/minute and 80 LLM calls/minute, plus embeddings and ingestion. These inputs are hypothetical; measure actual per-stage/model demand and compare it with the provider project's quotas. Different models and token categories may have different quota buckets. [OpenAI rate-limit guidance](https://developers.openai.com/api/docs/guides/rate-limits).

A useful staging acceptance run should:

1. Seed 100 synthetic accounts with representative organization/private collections and realistic document counts, sizes and graph density.
2. Test 10 and 20 active sessions with realistic pauses, then a simultaneous burst. Exercise both one shared collection and more than eight separate collections to expose cache churn.
3. Mix queries, source/PDF viewing, chat saves and two ingestion jobs; include large batches and concurrent uploads.
4. Measure p50/p95 time to progress and completed answer, errors/429s, event-loop delay, memory, CPU, queue age, database connections, provider limits and actual tokens/cost. Agree acceptable response targets before testing.
5. Test cancellation, browser disconnect/reconnect, database/provider failure, key rotation during queued work and worker/app restart.
6. Run beyond the initial warm-cache period and verify memory/queue growth stays bounded. A host-size recommendation should be based on these results.

## Per-user API keys and spending design

For this organization, the simplest default is an **organization-funded service credential with an explicit allowance per BRON user**. Personal provider keys can remain optional. This gives administrators predictable funding while users can see who pays. Do not create a provider project per user unless separate provider-side billing or security boundaries require it.

The settings screen should show the active funding source, provider/model, masked key, validation state, last successful use, current-period spending, reserved/in-progress spending, limit, remaining allowance and reset date. Provide test/replace/remove actions and explain what happens to queued jobs. A format check alone does not establish that a key works or has access to both generation and embedding models.

Administrators need organization totals, allocations, per-user and per-collection usage, query versus ingestion spending, high-cost operations, alerts, and an export. Show estimated amounts and unknown/unsettled charges separately. Provider keys must remain hidden from those reporting screens. Use integer micro-units or exact decimals for accounting, with the billing currency and price version recorded; an EUR display needs an explicit exchange-rate policy if the provider bills another currency.

Recommended accounting flow:

1. Resolve the authenticated user, billing account, credential/version, model and operation ID on the server.
2. In a short database transaction, lock/update the relevant user and organization budget rows. Admit only if `spent + reserved + proposed reservation <= limit` at both levels. Include a provider-call attempt identifier so repeats cannot settle the same charge twice.
3. Commit the reservation before dispatch; do not hold the transaction open during the provider call. Bound input and maximum output/reasoning tokens using a controlled price table. Include embeddings, planning, reranking, calculations, answer review, document processing and any retries.
4. Settle with returned usage and release only the unused reserve. Record cached input separately. On timeout, cancellation or uncertain failure, retain a conservative reservation and reconcile; a missing usage value is not zero cost.
5. Reconcile against provider reporting. Notify at agreed thresholds, such as 80% and 95%; block further billable work when the allowance is exhausted. Keep reading existing documents/chats available.

Use a fixed billing-period identifier for reservations so work crossing a month boundary is handled consistently. For long ingestion jobs, reserve an approved envelope up front or reserve each bounded next step and visibly pause when funds run out. A concurrency test must prove that two requests near a user's limit cannot both consume the same remaining allowance, including across two app instances.

OpenAI's current documentation provides optional organization/project **hard spend limits** as well as alerts. Alerts alone allow spending to continue, and hard-limit enforcement can have a propagation delay. Use provider enforcement as another protection, while enforcing BRON user allowances locally. A personal key's BRON allowance cannot govern its use in other applications. [OpenAI spend limits](https://developers.openai.com/api/docs/guides/spend-limits).

Secret storage should preserve the existing encryption and owner scoping while adding credential identity/version and a rotation procedure. Protect the master key independently from the encrypted database; use the host's secret manager and restricted service credentials. Removing a key from BRON does not revoke it at its provider. [OWASP secrets management](https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html).

## Hosting-partner handoff

The deployment comprises more than an image: an HTTPS/authenticated entry point, application container, persistent PostgreSQL, persistent files, injected secrets, and operations/backup ownership. A separate ingestion worker is the recommended next deployment capability; it is not yet a separately configurable service in the supplied Compose file.

Provide or agree:

- A tested Linux image and immutable digest, target CPU architecture, release notes, vulnerability scan/SBOM, and a rollback/migration procedure.
- Domain/TLS and Cloudflare Access issuer/audience. The implementation currently only accepts `scp.nl`; changing `BRON_ALLOWED_DOMAIN` alone does not change that verification policy.
- Private database connectivity, restricted runtime and migration roles, durable file storage writable by UID 10001, and capacity limits. The current Compose file wires its own local database; managed PostgreSQL requires an explicit deployment adaptation.
- Encryption master key, organization provider key if enabled, allowed hosts and initial administrator addresses through the agreed secret channel. Keys and data must stay outside the image and Git.
- Egress to the configured model provider and Cloudflare JWKS. The current model and embedding-model access must be confirmed for the actual provider account; no model pricing or entitlement was assumed in this review.
- Streaming-compatible ingress, request size limits and timeouts. Compose binds the app only to host loopback; a containerized proxy may instead need access over the internal Docker network.
- Coordinated database/file migration, an independently protected encryption-key backup, a restore rehearsal and tested account ownership after moving the identity configuration.
- Resource limits, health/readiness and worker checks, log/metric retention, alert recipients, maintenance ownership, update cadence and a data-deletion/offboarding policy.

If Cloudflare remains in front, its published upload limits are currently 100 MB for Free/Pro and 200 MB for Business; larger requests need a suitable configuration/path. A 500 MB batch should generally be split or uploaded through a specifically designed route. Proxy timeout behavior also needs end-to-end testing; setting the origin to 300 seconds does not override every intermediary. Existing 15-second stream heartbeats help but require validation through the partner's actual proxy chain. [Cloudflare upload limits](https://developers.cloudflare.com/support/troubleshooting/http-status-codes/4xx-client-error/error-413/), [connection limits](https://developers.cloudflare.com/fundamentals/reference/connection-limits/).

## Product improvements for a complete shared service

In addition to the production gates, prioritize a first-use setup that clearly shows available collections and funding, helpful key/provider error states, a visible queue or capacity message, persistent operation recovery after a lost browser connection, and document/job lifecycle controls. Chat revision conflicts already have a reload path; improve copy/export recovery for unsaved work before discarding it.

Establish repeatable answer-quality checks covering citation support, abstention, Dutch output, prompt injection in documents, cross-user/collection leakage and deletion/revocation. Existing source review and functional tests are useful, but neither proves factual correctness. Schedule model/index changes through those evaluations. For scans or chart-heavy uploads, clearly explain that current ingestion extracts text and does not perform automatic OCR or dedicated visual table/chart extraction.

## Validation completed

| Check | Result |
| --- | --- |
| Backend suite, including real PostgreSQL integration tests | 169 passed |
| Authentication tests | 6 passed |
| UI tests | 26 passed |
| UI TypeScript checks | Passed |
| UI production build | Passed into a separate temporary output directory |
| Cloudflare Worker tests | 3 passed |
| Additional synthetic account/admission/provider isolation probe | 100 accounts; 20 held slots across two stores; overflow and per-user limits enforced; 20 mock provider clients isolated |
| Targeted accounting observations | Confirmed personal-to-organization fallback after key removal and missing forwarded stage label |
| Linux Docker build/run, real provider load and full backup restore | Not performed |

The checks used existing local Python/UI dependencies. They do not replace a clean Linux image build. The normal local database was offline, so integration tests used an isolated temporary PostgreSQL cluster with synthetic records; that cluster was stopped afterward. Initial file/network restrictions were resolved for the checks. No paid model calls were made. No real user records or raw credentials were inspected or copied into this report.

Local diagnostic logs and the synthetic probe are under ignored `var/hosting-audit-*` / `var/hosting_audit_probe.py`; they are not release artifacts. Application source remained unchanged.

Recommended sequence: first fix release packaging, upload limits and database privileges; next implement the funding policy and monetary ledger; then separate and instrument ingestion, prove restore/restart behavior, and run the representative 10/20-user acceptance test before broad rollout.

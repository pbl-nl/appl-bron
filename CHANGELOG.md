# Changelog

[Home](README.md) · [Release process](CONTRIBUTING.md)

## 4.4.0 - processing controls and Hybrid uploads, 24 November 2026

- Stop, resume, continue with Quick, retry or delete individual reports from collections and processing. Select up to 100 reports for compatible bulk actions, with Dutch/English confirmation and cost explanations.
- Save control intent before acknowledging it, block old workers from sending new requests or publishing, and reconcile outstanding batches independently of ingestion workers. Preserve completed results for continuation and retry remote cleanup without repeatedly cancelling an already cancelling batch.
- Delete the document and its search index, clean up original/provider files in the background, and allow the same file to be uploaded again with a new source ID.
- Add Hybrid: initial independent extraction uses Batch; embeddings and dependent follow-ups use regular requests. Keep existing prompts, chunking, model settings and atomic publication. An optional waiting limit explicitly authorizes continuation at regular pricing; it is off by default.
- Pack batches into remaining configured queue capacity, accounting for encoded size and embedding-input limits. Make per-document concurrency and the installation's Batch quota group configurable; retain the shared regular-API admission controller.
- Show stopped work, completed Batch submissions, oldest outstanding Batch time and an optional switching deadline. Correct select-all for expanded completed reports and preserve uncertain Batch outcomes on retry.

Startup applies an additive processing-control migration, including a replacement uniqueness rule that permits re-upload after deletion. Existing indexes require no rebuilding. Back up the database, originals and encryption key before upgrading. Functional checks use deterministic providers; no live latency or cost improvement is claimed. See [operation and recovery](docs/INGESTION.md) and [release checks](docs/RELEASE_CHECKS.md).

## 4.3.2 - Python startup, project layout and ingestion recovery, 20 November 2026

- Run `start_bron.py` and `stop_bron.py` directly from Python or an approved IDE. `Start-BRON.cmd`, `Start-BRON.ps1` and the existing Windows icon use the same local setup, database and port 9636. Python 3.12/3.13 and PostgreSQL 17 remain prerequisites; the release ZIP includes the compiled interface.
- Group retrieval and answer generation under `backend/pipeline/`, serve the source viewer from `backend/static/`, place public defaults in `config/`, and consolidate operational documentation under `docs/`. Update imports, tests, Docker and release packaging together. Keep machine configuration, original documents, credentials and local archives excluded from releases.
- Preserve already dispatched ingestion responses when another chunk waits for provider capacity. Check interruption before every subsequent HTTP request, including split embedding batches and calls waiting for capacity. Completed checkpoints remain reusable; safely blocked requests stay retryable without recording billed usage.
- Make the optional legacy development-credential source explicit through `BRON_DEV_API_ENV_FILE`; the local starter continues to isolate its settings from hosted/demo configuration.

No database migration or document re-indexing is required. See [getting started](docs/GETTING_STARTED.md), [project/storage map](docs/PROJECT_STRUCTURE.md) and [release checks](docs/RELEASE_CHECKS.md). This release does not deploy or reconfigure the hosted demo.

## 4.3.1 - worker startup correction, 15 November 2026

- Initialize the database schema in the API parent before spawning workers. Child workers and replacements connect without repeating migrations, avoiding table-lock conflicts with active ingestion.
- Exercise both real-worker tests while an ordinary job-table write lock is held. Keep interrupted fixture responses blocked until explicitly released so machine timing cannot turn an interrupted request into a completed report.

The 4.3.0 changes were merged, but its post-merge validation exposed this race and prevented publication. This patch retains those changes and requires no re-indexing. See [release checks](docs/RELEASE_CHECKS.md).

## 4.3.0 - resumable ingestion and optional Batch processing, 15 November 2026

- Add Quick / Can wait upload modes for files and folders, with Dutch/English explanations, accessible controls and honest waiting states. Preserve the selected mode on retry.
- Coordinate regular API requests across processes in PostgreSQL, with shared limits/cooldowns, bounded retries, chat preference and aging for waiting reports. Keep Batch queue capacity separate.
- Save extracted text, verified model/vector responses and completed extraction stages. Resume verified work after interruption; record known usage once. Ambiguous provider outcomes and changed credentials require an explicit retry.
- Submit and recover OpenAI Batch frontiers without occupying an ingestion worker. Match exact request IDs, retain successful partial results and preserve remote cleanup work after document deletion.
- Run isolated ingestion worker processes with bounded concurrency, restart backoff, clean shutdown and publication fencing. Existing documents require no rebuilding.

The database migration is additive. See [ingestion operations](docs/INGESTION.md), [performance evidence](docs/PERFORMANCE.md) and [release checks](docs/RELEASE_CHECKS.md). Batch support is limited to verified direct OpenAI model combinations; API permissions are checked when a batch is submitted.

## 4.2.0 - faster ingestion and bilingual interface, 15 November 2026

- Batch final graph-vector writes within each private ingestion attempt, with at most two embedding requests in flight. Keep the process-wide LightRAG guard and require successful vector persistence before publishing an index. Show measured search-vector progress before saving.
- Reuse identical search-query embeddings within one operation, bounded to 128 entries and isolated by provider/credentials. Bound outgoing embedding batches by both input count and token count; never truncate source text to fit a batch.
- Add a persistent English/Dutch interface selector, including collections, processing, questions, settings, administration, graph controls and source-viewer controls. Source documents, titles, stored answers and answer-generation instructions retain their original language.
- Update explanations immediately beneath dropdowns to describe the selected retrieval, planning, context, answer and provider options.
- Load optional screens, diagrams and code highlighting on demand. Remove unused legacy LightRAG API methods, stores, navigation, language resources and two dependencies; update the current architecture, code map and startup documentation.

The deterministic ingestion benchmark reduces 192 embedding requests to 5 for the same 192 texts, with equivalent saved graph, vectors and source metadata. This measures request overhead, not live-provider report duration or answer quality. See [performance measurements](docs/PERFORMANCE.md) and [release checks](docs/RELEASE_CHECKS.md). Existing indexed reports do not require rebuilding; restart BRON to use the new processing code.

## 4.1.1 - reliable ingestion and per-report progress, 15 November 2026

- Prevent simultaneous imports from entering LightRAG's process-wide pipeline together. Waiting reports remain queued while one report builds its index; query handling stays available.
- Give every processing attempt a fresh temporary storage namespace so retries cannot reuse stale in-memory state from a removed index.
- Restore detailed per-report processing information: current phase, observed fragment count, elapsed time, recent activity and expandable stage history. Show a progress bar only for a measured count; graph merging and saving remain explicit phases without a guessed completion percentage.
- Persist bounded structured progress with each job and expose it through the existing collection-authorized endpoints. Do not publish LightRAG's global raw log stream.

Existing indexed reports require no re-ingestion. Restart BRON after installing the update, then use **Opnieuw proberen** for a previously failed report. The additive database migration runs at startup. Functional and visual validation is recorded in [release checks](docs/RELEASE_CHECKS.md).

## 4.1.0 - processing, partner access and optional bibliography, 15 November 2026

- Add a persistent processing overview for regular users with queued, running, available and failed documents across permitted collections. Keep processing visible while users navigate, ask questions or switch collections; show safe error messages and retry controls for users with write access. Discard stale collection/document responses after navigation.
- Allow exact verified email domains `scp.nl`, `pbl.nl` and `uu.nl` by default across hosted sign-in and account/group administration. Add `BRON_ALLOWED_DOMAINS`, preserve explicit legacy single-domain configuration, and document the separate Cloudflare Access policy update.
- Add a dry-run-first collection copy tool for an existing indexed PDF organisation collection and an empty target. Validate embedding compatibility, row counts and file/database hashes while preserving target accounts, permissions, chats, credentials and provider settings.
- Add an experimental bibliography route, off by default, for narrowly recognized author/report questions. Use reviewed PDF-hash-bound metadata and source passages within the authorized document scope, cap evidence at 4000 tokens, and retain normal answer generation, citations and review. Fall back to ordinary retrieval when the question or evidence is unsuitable. Keep explanations under expandable settings controls.
- Declare Pillow as a runtime dependency so uncached PDF source pages can render.
- Add `Start-Demo.cmd` so a prepared Windows host can run the existing guarded demo launcher from File Explorer, with startup errors kept visible.
- Align release identity, container image and local/demo startup checks at 4.1.0.

After file transfer, document processing continues while BRON is running. Keep the browser open during transfer and the BRON host running until processing completes. Functional, visual and deployment validation is recorded separately in [release checks](docs/RELEASE_CHECKS.md).

The [offline bibliography component trial](docs/experiments/metadata-layer-2026-11-15.md) used 31 targeted questions, including 29 with positive evidence anchors. Complete nominated evidence rose from 25/29 to 28/29 at a 2000-token cap and from 27/29 to 28/29 at 4000. Flat and typed metadata returned identical evidence; diagnostic routing roughly halved serialized context length. No model or embedding calls were made, so these results do not measure full-pipeline answer quality or actual cost savings.

## 4.0.1 - provider setup validation, 13 November 2026

- Adjust the short chat connection test for the default `gpt-6-luna` model so its reasoning/output budget does not incorrectly reject a usable connection.
- Report whether chat or embedding validation failed and provide safe, actionable diagnostics without exposing credentials or raw provider responses.
- Keep saving conditional on successful chat and embedding checks. Existing saved credentials and configuration are not changed by a failed test.

The cause of the reported user's setup failure remains unconfirmed. This patch does not establish that their API key, account quota or model access is valid. Focused validation is recorded in [release checks](docs/RELEASE_CHECKS.md).

## 4.0.0 - local startup and setup, 13 November 2026

- Add one-icon local startup (`Start-BRON.vbs`), a browser setup window, prerequisite feedback, PostgreSQL provisioning/existing-database connection, and repeat-start detection. Keep the private local configuration separate from the authenticated demo.
- Open provider setup automatically when credentials are missing. Select OpenAI or an OpenAI-compatible API, configure chat and embedding endpoints/models/keys, and test before saving encrypted credentials. Preserve embedding compatibility for indexed documents.
- Harden collection file/folder selection and upload error handling; keep asynchronous actions responsive and show failures instead of losing the app. Native operating-system chooser reproduction remains unverified in this automation environment.
- Remove nine obsolete frontend files, unused Sonner build customization and environment declarations, a duplicate ignore rule and the outdated sibling-project language-detector fallback. Retain active experimental features, licenses and research evidence.
- Correct release packaging for extracted source downloads: include desktop launchers, scripts and documentation; exclude private/runtime files and verify archive hashes.
- Update current setup and deployment guidance. Keep earlier hosting reviews explicitly historical.

Functional and visual evidence is recorded in [release checks](docs/RELEASE_CHECKS.md). Provider/output validation used a synthetic local provider, not a live answer-quality benchmark.

## 3.5.0 — initial Git release, 1 November 2026

- Import the existing cleaned 3.5 application, preserving its retrieval defaults, PostgreSQL collections, access control, chat storage, ingestion and source viewer.
- Include the source review and calculation/citation repairs retained after the October pilot investigation. Experimental retrieval and research settings remain optional.
- Add a clear README, navigation, simple architecture overview and a 76-row feature experiment table, preserving test-specific metrics and token-accounting limits.
- Add explicit deployment environment selection and Windows Cloudflare demo startup with authentication/version checks and verified Worker origin updates.
- Keep secrets, runtime databases, original documents, chats, provider traces and private host configuration outside Git. Use Git tags for subsequent releases.

Validation for this import is recorded in `docs/RELEASE_CHECKS.md`. Historical answer-quality measurements are in the experiment table; functional release checks do not establish a new benchmark score.

# Release checks

[Home](../README.md) · [Changelog](../CHANGELOG.md) · [Release process](../CONTRIBUTING.md)

## BRON 4.4.0 - processing controls and Hybrid uploads, 24 November 2026

| Check | Result |
| --- | --- |
| Full backend/authentication suite | 360 tests in 290.059 seconds: 359 passed, one optional pgvector-extension test skipped |
| Recovery regression | The earlier full run exposed unconditional resetting of uncertain Batch requests on Retry. Retry now resets uncertain regular requests only for Quick/Hybrid; the existing Batch safeguard and Hybrid regular-outcome regression both pass |
| Upgrade compatibility | A populated 4.3.2 schema upgrades and reopens twice while preserving its processed document and original chunk. New control states are accepted and a deleted hash can be re-uploaded under a new source ID |
| Processing contracts | 13 new cases use HTTP routes, disposable PostgreSQL, the actual SDK and LightRAG with a deterministic provider: atomic permissions, cancellation while sending/uploading/submitting, preserved paid results, deletion/re-upload, stale publication prevention, deadlines, Hybrid request/index equivalence and packing into remaining quota |
| Interface | 66 tests / 1,078 assertions, TypeScript and production build pass |
| Proxy and Windows scripts | Three proxy cases pass under Bun; direct Node execution is blocked by this workstation's home-directory traversal permissions. The three versioned demo PowerShell scripts parse; CI runs the Node tests |
| Browser workflow | Dutch/English, persisted language, stop/resume, Quick continuation, completed-document deletion, successful re-upload with duplicate detection, Hybrid folder import with opt-in deadline, three-job bulk stop and Quick continuation verified. All three reports reached Available and survived a server restart; health reports healthy 4.4.0 |
| Responsive interface | Desktop and 390-pixel view checked, including the bulk confirmation. Document width equals viewport width. Expanded completed files participate in select-all; empty visible selections are disabled. No browser console errors observed after restart |
| Release contents | 307 staged source files, zero scanner findings; 427 packaged files with verified manifest hashes. Private plans, UX notes, runtime data and credentials are excluded; staged diff passes whitespace checks |

The first PR run passed the source scan but exposed import-order dependence in the existing HTTP security-message test: another UI test could create the Axios client before its adapter spy was installed. That regression now runs its unchanged transport assertions in an isolated Bun test process. This changes test isolation only; production HTTP behavior is unchanged. CI validates this follow-up and builds the published archive.

Browser checks use a separate disposable database, synthetic reports and a deterministic provider. No live-provider speed/cost benchmark or hosted-demo deployment is claimed. Startup migration preserves existing indexes and supports new control states and re-upload after deletion. CI validates the PR and merged source before creating the immutable release tag and ZIP.

## BRON 4.3.2 - Python startup, layout and ingestion recovery, 20 November 2026

Both the standards review and the behavior review cover the combined changes from
`v4.3.1`. The ingestion review found that later embedding sub-batches and requests
waiting for capacity could still reach the provider after a sibling interrupted the
attempt. The dispatch guard now runs immediately before each real HTTP request;
saved responses remain replayable. Follow-up review found no remaining blockers.

| Check | Result |
| --- | --- |
| Full local backend run | 347 tests in 426.260 seconds: 345 passed, one optional pgvector extension test skipped, and one existing fairness fixture failed because its 100 ms age threshold elapsed during setup. The fixture now explicitly places fresh and aged reports on opposite sides of a 60-second threshold; production scheduling is unchanged |
| Final gateway check | All 12 provider-gateway tests passed together in 22.789 seconds after the fixture correction; both reviewers cleared that correction |
| Ingestion regression evidence | Running the original ingestion module against the delayed-response regression failed: one dispatched response remained uncertain after a sibling capacity deferral. The revised implementation preserves the completed response and resumes without resending it |
| Dispatch and recovery | Real PostgreSQL journals and deterministic SDK transport verify split embedding batches, replay while dispatch is stopped, resuming only unsent work, exactly-once recorded usage, and interruption during capacity admission without HTTP or billed usage |
| Interface and proxy | 63 interface tests / 1,061 assertions, TypeScript, production build and all 3 Node proxy tests passed |
| Python launch and browser | Direct Python start/stop from an unrelated working directory, existing collections after relocation, and a separate fresh ZIP installation with its own database were checked in Edge; those checks preceded the version bump and are documented in [local validation](LOCAL_VALIDATION.md) |
| Windows launchers | Six affected PowerShell entry points parse; the existing Windows and new Python entry points share the local starter |
| Release archive | 422 files; required launcher, backend, configuration and compiled-interface paths present, every manifest hash verified, private/runtime paths excluded |
| Repository scan | 302 staged source files, zero findings; staged diff passes whitespace checks |

Model calls in these tests use deterministic responses. No hosted deployment,
database migration or document re-indexing is part of this release. GitHub validates
the PR and the merged source again before publishing the immutable tag and ZIP.

An earlier focused run also reached a real-worker startup timeout under concurrent
build load; that worker test passed in the full sequential run. The first gateway
recheck passed the corrected fairness case but hit an existing one-second advisory
lock probe timeout. These workstation timing failures are retained here; they are
not represented as a clean full local pass. Publication requires a clean CI run.

## BRON 4.3.1 - worker startup correction, 15 November 2026

The 4.3.0 PR checks passed, but post-merge run `43762489995` found a worker
migration/job-claim deadlock and an interruption test that could outlive its fake
provider's eight-second wait. Publication stopped before creating a release.

The real-worker fixture now holds an ordinary job-table write lock during startup,
processing and restart. The unfixed code failed in 4.744 seconds with a blocked
schema lock; the connection-only worker path passed in 7.664 seconds. The API
parent still performs normal initialization/migrations. Provider fixtures wait for
explicit release, including on cleanup, so delayed scheduling cannot silently
complete an intentionally interrupted request.

The 37 focused worker, ingestion execution and local starter tests passed in
52.247 seconds. The three versioned PowerShell entry points parse. The full GitHub
validation and packaging workflow gates publication of this patch release.

## BRON 4.3.0 - resumable ingestion and Batch processing, 15 November 2026

| Check | Result |
| --- | --- |
| Backend | 330 tests passed in 238.292 seconds; 28 affected Batch/concurrency/progress tests also passed together after fixing test logger isolation |
| Authentication and proxy | 9 signed-identity tests and 3 Worker tests passed; Worker tests ran under Bun because Node cannot traverse the workstation home directory in this environment |
| Interface | 62 tests / 1053 assertions, TypeScript and production build passed |
| Durable recovery | Real PostgreSQL verifies additive migration, saved responses, atomic usage, changed inputs/credentials, uncertain outcomes, deletion and late-publication fencing |
| Batch workflow | Actual SDK HTTP transport and LightRAG, with a deterministic provider: upload through ASGI, worker recreation between rounds, out-of-order/partial/expired results, exact resubmission of missing requests, canonical indexes and cleanup. No regular-route fallback |
| Batch lifecycle | Eight database/SDK cases cover permission failure and explicit retry, cancelled submission ownership, transient result download, orphan reconciliation and retryable remote cleanup |
| Worker processes | Two actual child workers overlap and publish separate complete indexes. Shutdown during real SDK HTTP requests leaves no live lease/partial index; restart holds uncertain requests without repeating them |
| Offline performance | Warmed two-report fixture: serial 3.089 s, two isolated processes 1.667 s at 200 ms simulated provider latency; canonical outputs match. This is not a live speed claim |
| Browser | Dutch/English selector and waiting/recovery messages, keyboard operation, preserved source titles and progress, desktop and 390 px mobile layout checked; no horizontal overflow |
| Live provider | Saved chat (`gpt-6-luna`) and embedding (`text-embedding-3-small`) connection tests passed. A normal Windows restart loaded 4.3.0 and applied the migration successfully; the tool process itself cannot open external sockets (Windows 10013) |
| Live ingestion and answer | Two tiny synthetic Quick reports submitted together both completed (17.4/17.6 s). Ten ingestion requests recorded 14,846 input and 1,543 output tokens. A question returned the correct weekday in 6.05 s, citing only the selected report; its source page returned HTTP 200. These small examples are functional checks, not representative performance benchmarks |
| Live Batch | OpenAI completed the first embedding and chat-extraction batches; BRON retrieved their results and submitted the dependent follow-up extraction. Waiting releases the worker and lease. The complete report remains pending; the synthetic validation collection is retained for observation without blocking delivery |
| Release archive | 411 files; required modules and compiled UI included, all manifest hashes verified, private paths excluded. Repository scan: 291 staged files, zero findings. Compose and all four Windows launch/demo scripts parse; versions agree at 4.3.0 |

Visual checks used a disposable database with synthetic reports; its server and database were removed. The later live run used a separate, clearly named personal collection in the restarted local app and synthetic text only. A database/configuration/original-file backup preceded that restart; existing reports were not reprocessed. Quick ingestion and a sourced answer passed against OpenAI. Full Batch-report completion and representative throughput/cost remain unverified. No hosted deployment or published release is claimed. See [operation and recovery](INGESTION.md) and [performance evidence](PERFORMANCE.md).

**Launcher cleanup:** the original workstation now uses root `Start-BRON.vbs` / `Start-BRON.cmd` and `Stop-BRON.cmd`, all pointing to the same local installation. Seven old pilot launchers were archived with corrected relative paths. The stale `Start-Collections.ps1` startup was replaced with a compatibility redirect. Four CMD/PowerShell dispatch checks passed from a different working directory with spaces in the path and nonzero exit propagation; all eight affected PowerShell entry points parse. The 25 existing startup/package tests pass. The existing VBS shortcut was unchanged; direct Windows Script Host execution is denied in the tool environment. The running 4.3.0 app stayed healthy and was not restarted for this cleanup.

## BRON 4.2.0 - performance and interface language, 15 November 2026

| Check | Result |
| --- | --- |
| Backend | 281 full-suite tests passed in 101.370 seconds; the final nine-test provider suite also passed after adding the oversized-input boundary (one additional case) |
| Authentication and proxy | 9 signed-identity tests and 3 Worker tests passed |
| Interface | 55 tests / 1011 assertions, TypeScript and production build passed; the language persistence tests also passed after the browser-title correction |
| Ingestion correctness | 19 focused tests passed, including equivalent persisted graph/source/vector output, concurrent jobs, retry, cancellation, failed embedding, failed persistence and private namespace cleanup |
| Offline performance | 192 embedding calls became 5 for the same 192 texts and 2 LLM calls; maximum concurrency remained 2. Warmed fixture duration was 4.892 s versus 0.504 s at simulated 20 ms API latency |
| Startup assets | Main JavaScript entry fell from 2,336,721 to 833,786 bytes. Optional screens, Mermaid and code highlighting load on demand; this is a byte-size measurement, not a measured browser startup time |
| Browser | English/Dutch switched immediately; English survived reload; selected retrieval help changed from focused selection to follow-up search in both languages. Administration loaded on demand. The final tab title followed the selected language |
| Content boundary | A real question through the local test provider returned the unchanged Dutch answer in an English interface. Opening its citation showed English viewer controls around the original Dutch passage |
| Independent review | No blocking findings in provider isolation, vector persistence/cancellation, removed legacy modules, source-viewer safety or translation namespace coverage |

[Selected-option help](release-v4.2.0/english-settings-help.png) and [English interface with original source](release-v4.2.0/english-original-source.png). The browser run used a disposable database, synthetic reports and a deterministic local HTTP provider. Both readable test reports completed; a deliberately blank PDF remained failed. The test server and database were removed afterwards. User documents were not reprocessed. These checks establish functional behaviour and reduced request overhead, not live-provider throughput or answer quality. See [performance details and reproduction commands](PERFORMANCE.md).

## BRON 4.1.1 - ingestion correction and progress, 15 November 2026

The v4.1.0 failure was reproduced without a database or external provider: two independent documents entering real LightRAG concurrently returned before one index existed, and retrying a job reused stale namespace state after the temporary files were removed. The regression command is `python -B -m unittest checks.test_ingestion_concurrency`; both original cases failed before the fix.

| Check | Result |
| --- | --- |
| Full backend regression suite | 267 passed in 128.362 seconds against isolated PostgreSQL databases and deterministic providers |
| Authentication and proxy | 9 signed-identity tests and 3 Worker tests passed |
| Interface | 38 tests / 494 assertions, TypeScript and production build passed |
| Original failure regressions | Six real-LightRAG tests passed: concurrent jobs, retries, waiting/running cancellation, private namespace cleanup and real progress events |
| Progress safety | Seven helper tests and five overview integration tests cover job context, nested sanitization, access scope, terminal flush and stale-worker writes |
| Independent review | No blocking findings; reviewer reran 13 focused backend and five interface cases |
| Visual / actual ingestion | Two pairs of synthetic documents were submitted together through the real ingestion pipeline. They completed sequentially with separate indexes. Browser showed queued/active counts, `2 van 5 tekstfragmenten` and a measured bar, then automatic availability. Expanded completion history showed extraction, entity/relation merge, saving and completion; duration stopped at completion |
| Failure visibility | A deliberately blank PDF remained failed with its safe explanation and authorized retry control |

[Observed processing screen](release-v4.1.1/ingestion-progress.png). The visual run used a deterministic local HTTP provider and a disposable database; it does not establish live-provider answer quality or a processing-speed improvement. Existing user documents were not used as test fixtures or reprocessed. The local user app requires a normal Windows restart to load the new backend; no live demo deployment is claimed here. Clean-run CI and publication are required by the release workflow.

## BRON 4.1.0 - 15 November 2026

The following local checks cover the combined source with the permission-scoped processing overview, exact SCP/PBL/UU domain policy, collection-copy tool, optional bibliography routing, stale-response fix, query-settings changes and Pillow dependency.

| Check | Result |
| --- | --- |
| Backend regression suite | 252 passed in 79.076 seconds, including bibliography routing and uncached source-page rendering; isolated PostgreSQL test databases and controlled provider responses |
| Signed identity/authentication suite | 9 passed in 0.272 seconds |
| Interface tests | 32 passed; 466 assertions in the final interface run |
| TypeScript and production build | Passed; final Vite build completed in 18.45 seconds before the combined backend run |
| Cloudflare Worker tests | 3 passed using Bun |
| Repository privacy scan | 249 current source files checked, including all metadata experiment files; 0 findings. Staged-source scan repeated before branch publication |
| Release metadata and script syntax | Backend/interface/container versions agree at 4.1.0; Compose YAML and all four existing PowerShell startup/demo scripts parse |
| Demo start icon | `Start-Demo.cmd` passed static review; no live demo process was started from the restricted automation shell |
| Release archive | 364 files; required new modules/experiment artifacts/start icon and compiled bibliography option present; private-path exclusions and every manifest hash verified. Rebuilt from the staged source list before branch publication; clean CI validation subsequently passed |
| Existing collection transfer | Actual ten-report collection restored and checked: 650 PDF pages, all ten PDF hashes match, source-page rendering works, target configuration unchanged; no provider calls |
| Bibliography runtime proof | 16 cases passed against the actual read-only ten-report catalogue; all ten reviewed PDF hashes matched, with zero model calls |
| Visual processing flow | Regular member selected and uploaded a PDF through the actual Edge file chooser, saw the queue count and processing view, then switched to New conversation; completion automatically displayed the ready banner, selected one available document and enabled Start conversation |
| Query settings | Advanced explanations were collapsed; the bibliography option was unchecked by default, checking it showed one active experiment, and reset restored Off and the unchecked state |
| Answer and cited source | Submitted a question through the browser, received a Dutch answer with a citation, and opened the original PDF at page 1 with 28 highlighted words; deterministic loopback provider, actual ingestion/source pipeline |
| Hosted access policy | Saved Cloudflare Access Allow policy observed with the three email domains `scp.nl`, `pbl.nl` and `uu.nl`; actual partner sign-in remains unverified |
| Live demo host | Not started from automation; requires a native Windows launch and authenticated question/source check |

The [bibliography component trial](experiments/metadata-layer-2026-11-15.md) used 31 targeted questions, of which 29 have positive evidence anchors. Complete nominated evidence improved from 25/29 to 28/29 at a 2000-token cap and from 27/29 to 28/29 at 4000. Flat and typed representations returned identical evidence; diagnostic routing roughly halved serialized context length. This offline trial made no model or embedding calls and does not measure full-pipeline answer quality or actual API cost savings.

**Release outcome:** [merged-commit validation](https://github.com/KevinWittenberg/BRON/actions/runs/43711077552) passed and v4.1.0 was published. **Remaining deployment validation:** start the live demo from the user's normal Windows session and verify authenticated partner login/question/source flows. Browser checks used a deterministic loopback provider and do not establish live-provider answer quality. A saved Access policy does not prove a successful partner login. No hosted deployment success is inferred from local tests. Earlier evidence below applies only to its named release.

## BRON 4.0.1 - provider setup patch, 13 November 2026

Focused validation passed: 19 provider/setup tests and 8 input-security tests, plus the production interface build. The regression reproduces a successful HTTP response whose reasoning consumed the test budget before visible output; the default Luna probe now reaches both chat and embedding validation. Actual SDK HTTP/network error cases verify stage-specific messages and secret redaction. An independent review reran 8 focused cases without blocking findings.

The reported user's exact setup failure has not been confirmed. The running local test instance was found to inherit a restricted Windows token from the automation environment and was stopped for a fresh user launch from File Explorer. Successful validation of that user's API key and model access remains separate from these mocked-provider checks. Earlier v4.0.0 evidence below is unchanged and does not validate this patch.

## BRON 4.0.0 - 13 November 2026

| Check | Result |
| --- | --- |
| Backend regression suite | 209 passed, including provider/setup, upload and release-package tests |
| Signed identity/authentication suite | 6 passed |
| Interface tests | 21 passed; 434 assertions |
| TypeScript and production build | Passed |
| Cloudflare Worker tests | 3 passed using Bun; Node execution was restricted in this environment |
| First-run provider dialog | Visually confirmed automatic opening and endpoint/model controls for alternate provider |
| Provider save flow | Actual dialog tested against a synthetic local OpenAI-compatible provider; chat and embedding checks succeeded; Escape could not dismiss an in-progress save |
| Upload and processed output | Synthetic text submitted through HTTP API (202); real LightRAG ingestion completed; collection UI displayed `validatierapport.txt` as available without console errors |
| Native Windows startup | Start icon opens browser; first-run PostgreSQL provisioning creates a dedicated role without superuser/role/database creation privileges; repeat launch reuses the running instance |
| Graceful stop and restart | Native icon startup, shutdown and restart passed; a database marker survived restart and the saved connection/encryption key remained unchanged; 24 affected launcher/environment tests passed after the final shutdown change |
| Release-package guards | Extracted-source launchers/docs included; private/runtime exclusion and archive hash manifest verified |
| Clean Linux CI | [GitHub run for 7a73f04](https://github.com/KevinWittenberg/BRON/actions/runs/43430126132) passed: fresh dependency installation, repository scan, 209 backend + 6 authentication tests, 21 UI tests, TypeScript/build, 3 proxy tests and release ZIP packaging |

Screenshots: [first-run provider setup](release-v4/provider-setup.png), [provider validation](release-v4/provider-validation-fixture.png), [available imported document](release-v4/collection-import.png).

**Validation limits:** the native operating-system file chooser could not be conclusively driven in this automation environment: browser-extension file-URL permission was unavailable and the native window could not be rendered. The original reported chooser freeze therefore has no confirmed end-to-end reproduction here. Upload handling and processed output were exercised separately. The provider was a synthetic local fixture, so these checks do not establish live-provider answer quality. No clean-machine Windows installation or production application-container run is claimed.

## Historical BRON 3.5.0 checks

Checked 1 November 2026 for BRON 3.5.0.

| Check | Result |
| --- | --- |
| Backend regression suite | 169 passed; isolated test databases and stubbed model calls |
| Signed identity/authentication suite | 6 passed |
| Interface tests | 26 passed, 465 assertions |
| TypeScript | Passed |
| Production interface build | Passed |
| Cloudflare Worker tests | 3 passed |
| Deployment environment isolation | Included in backend count: explicit config is used alone; a missing explicit file fails without development fallback |
| Local database and API | Healthy; `/health` reports 3.5.0 and PostgreSQL |
| Direct tunnel | Health 200; anonymous identity request 401 |
| Public Worker | Origin binding updated and read back; public page redirects to existing Cloudflare Access login |
| Signed-in user check | User confirmed collection access, a real answer and opening a cited source through the public address |

The source folder itself is the Git checkout, so the live app and released code share the same source. The old root launcher now delegates to the 3.5 demo launcher. The database was backed up before deployment; private host configuration, original documents, chats and runtime logs remain outside Git.

The initial staged-file review uses the repository checker and a separate exact comparison against locally configured secrets. Only explicitly synthetic credential strings in input-security tests are allowed. Git author metadata uses a GitHub no-reply address. Detailed local logs and private audit receipts are retained on the host rather than uploaded.

No new answer-quality benchmark is claimed here. Refer to the [experiment table](experiments/all-experiments.md) for the existing quality results. Docker was not built on this Windows host. There is no automatic Windows startup or uptime guarantee for the Quick Tunnel.

# Release checks

[Home](../README.md) · [Changelog](../CHANGELOG.md) · [Release process](../CONTRIBUTING.md)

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

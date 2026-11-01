# Initial Git release checks

[Home](../README.md) · [Changelog](../CHANGELOG.md) · [Release process](../CONTRIBUTING.md)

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

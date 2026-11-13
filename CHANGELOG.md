# Changelog

[Home](README.md) · [Release process](CONTRIBUTING.md)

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

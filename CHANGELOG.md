# Changelog

[Home](README.md) · [Release process](CONTRIBUTING.md)

## 3.5.0 — initial Git release, 1 November 2026

- Import the existing cleaned 3.5 application, preserving its retrieval defaults, PostgreSQL collections, access control, chat storage, ingestion and source viewer.
- Include the source review and calculation/citation repairs retained after the October pilot investigation. Experimental retrieval and research settings remain optional.
- Add a clear README, navigation, simple architecture overview and a 76-row feature experiment table, preserving test-specific metrics and token-accounting limits.
- Add explicit deployment environment selection and Windows Cloudflare demo startup with authentication/version checks and verified Worker origin updates.
- Keep secrets, runtime databases, original documents, chats, provider traces and private host configuration outside Git. Use Git tags for subsequent releases.

Validation for this import is recorded in `docs/RELEASE_CHECKS.md`. Historical answer-quality measurements are in the experiment table; functional release checks do not establish a new benchmark score.

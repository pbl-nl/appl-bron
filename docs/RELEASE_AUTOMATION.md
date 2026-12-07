# Automated validation and releases

[Home](../README.md) · [Release process](../CONTRIBUTING.md) · [Validation record](RELEASE_CHECKS.md)

`.github/workflows/release.yml` validates pull requests to `main`. A push to
`main` that changes `backend/version.py` also publishes the tested version.
Maintainers may run the same workflow manually on `main`; other branches only
validate and produce a downloadable workflow artifact.

The validation job uses Python 3.12, Bun 1.3.0 and a disposable PostgreSQL 17
service. It checks repository contents, backend and authentication tests,
interface tests and types, the production build, and the authenticated proxy.
Provider responses in these tests are controlled fixtures; no production keys,
documents or account data are supplied. This is functional validation, not a
new answer-quality benchmark or a Windows desktop test.

Only after every check passes does the separate publishing job receive
`contents: write`. It verifies the ZIP checksum, creates `vX.Y.Z` at the exact
tested commit, and publishes a GitHub release with `bron-X.Y.Z.zip` and
`SHA256SUMS`. The ZIP includes the compiled interface, so recipients do not need
Bun unless they modify the source. Release notes come from the matching
`CHANGELOG.md` entry. Python and PostgreSQL remain prerequisites.

An existing tag pointing to a different commit stops publication. A completed
release for the same commit is left unchanged. If an interrupted run leaves a
draft, inspect that draft before retrying; the workflow will not replace its
assets automatically. No step deploys the public demonstration, changes its
origin or touches its database.

Actions are pinned to verified commit SHAs. GitHub Actions must be enabled for
the repository and repository policy must permit the publishing job's token to
write releases. A policy failure leaves validation artifacts available without
claiming a published release. Read the run in the repository's **Actions** tab
and verify the release tag and attached checksum after publication.

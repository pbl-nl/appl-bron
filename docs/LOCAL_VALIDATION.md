# Python startup and layout validation — 20 November 2026

This records the earlier layout/startup validation, performed while the app still
reported 4.3.1, before preparing release 4.3.2. Final release review and test results
are recorded separately in [Release checks](RELEASE_CHECKS.md).

## Direct Python startup

- Launched the root `start_bron.py` with Python 3.12 from an unrelated working
  directory, without invoking a CMD, PS1, VBS or environment activation script.
- `/health` returned `healthy`, version `4.3.1`, storage `postgresql` on port 9636.
- Opened the application in Edge and visually checked the collections screen:
  existing shared and personal collections were present after relocation.
- Ran `stop_bron.py` directly with Python and verified that port 9636 stopped listening.
- Confirmed that the workstation's older default Python 3.9 exits with an actionable
  instruction to select Python 3.12 or 3.13.

## Fresh handoff ZIP

- Extracted the source-and-built-interface ZIP into a separate, empty validation
  folder, without copying `.venv`, database data, documents, configuration or keys.
- Ran its `start_bron.py` with the installed Python 3.12 interpreter. It created a
  new virtual environment and successfully installed `requirements.txt`.
- The packaged interface passed its manifest check. Setup did not install or run Bun;
  the extracted copy had no `ui/node_modules` directory.
- Used the setup flow to create a separate PostgreSQL database and application role.
  The freshly installed app returned a healthy 4.3.1 response on port 9636.
- Opened the new instance in Edge: the first-run provider dialog showed
  "PostgreSQL is verbonden" and blank personal API-key fields.

## Regression and preservation checks

- Full Python suite: 343 tests, with one optional pgvector test skipped because this
  PostgreSQL server does not have that extension. Its ordinary PostgreSQL vector
  fallback test passed.
- The first full run had one failure in the existing provider-dispatch timing test
  (a 63 ms gap against its 75 ms threshold). Rerunning the entire provider-gateway
  test group together with packaging, environment and language-audit tests passed:
  18 tests. The timing test and provider implementation were not changed.
- Two additional regressions for explicit legacy development-credential paths were
  then added; all four environment-file tests passed.
- Frontend: 63 tests passed; TypeScript checking and production build passed.
- Authenticated proxy: all three Node tests passed.
- Both pre-existing uncommitted ingestion files retained their exact SHA-256 hashes.
  Git history was retained; the previous diff and move manifest remain in the private
  archive. The active PostgreSQL cluster and local configuration paths were relocated.
- Release-source scan found no credential-pattern or personal-workstation-path matches.
  The package excludes private configuration, archives, local tools and runtime data.

## Scope

This validates startup, onboarding, local data access and the covered regression
contracts. Model calls in automated tests use test responses; no new paid model or
embedding calls were made during the browser checks. The colleague's endpoint policy,
Python permissions, package-download access and PostgreSQL availability still need to
allow the documented prerequisites. Docker deployment and the public tunnel were not
started or republished for this change.

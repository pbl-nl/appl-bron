# Project structure and storage

The top-level **BRON** directory is the active Git repository. The current application
version is read from `backend/version.py`; releases are Git tags. There is no active
`versions/collections-v3.5` or V3 checkout to choose between.

```text
BRON/
  start_bron.py / stop_bron.py    Local Python entry points (also runnable in an IDE)
  run.py                        Configured server entry point for development/hosting
  admin.py / package_hosting.py  Administration and release tools
  backend/                      HTTP routes, access, PostgreSQL, providers, ingestion
    pipeline/                   Retrieval, evidence, calculations, answers and review
    static/source-viewer.html   Original-document viewer served by the backend
  ui/                           React/TypeScript source and frontend tests
  webui/                        Compiled browser app; included in the handoff ZIP
  config/                       Public query defaults and optional alias registry
  checks/                       Python regression tests and synthetic fixtures
  scripts/                      Python onboarding, maintenance and optional Windows scripts
  vendor/                       Third-party algorithm and attribution
  docs/                         Setup, architecture, operations and research history
  .env.example                  Hosting configuration template; no credentials
  .env.starter                  PRIVATE: generated local database URL and encryption key
  .env.local / .env              PRIVATE: optional manual-development/hosting settings
  secrets/                      PRIVATE: hosting credentials and identity configuration
  var/                          PRIVATE: runtime files (see below)
  .venv/                        Machine-specific Python dependencies
  local-tools/                  Workstation-only PostgreSQL/Cloudflare executables
  archive/                      Historical code/data/backups; never imported or packaged
  dist/                         Generated handoff/release ZIPs
```

## Where the actual data and keys live

| Information | Location |
| --- | --- |
| Local setup's database connection and master encryption key | `.env.starter`, created by `start_bron.py` |
| Personal chat and embedding API keys | Encrypted records in PostgreSQL; decrypted with `BRON_ENCRYPTION_KEY` |
| Optional shared provider keys | Explicit deployment environment or its private dotenv file; never in source code |
| Hosted demo settings on this workstation | `secrets/demo.env`, `secrets/demo-host.json`, `secrets/access.json` and the encrypted Cloudflare token |
| Collections, permissions, chats, document metadata, passages, vectors, graph, processing jobs and usage | PostgreSQL database selected by `BRON_DATABASE_URL` |
| Local original documents, page previews, provenance and answer audit files | `var/local-starter/data/collections/<collection-id>/` |
| Local upload staging and ingestion scratch | Under `var/local-starter/data/`, as selected by `BRON_DATA_DIR` |
| Local launcher state and install/server logs | `var/local-starter/` |
| Manual development/demo originals and runtime | `var/collections/`, `var/uploads/`, `var/scratch/`, `var/logs/` on this workstation |
| PostgreSQL's physical files on this workstation | `var/postgres/`; migrated from the historical V3 folder |
| PostgreSQL's physical files on a colleague's computer | Managed by their PostgreSQL installation; not automatically in the BRON folder |

The local launcher selects `.env.starter` explicitly, uses port **9636**, and strips
inherited `BRON_*` environment variables before starting the app. It therefore does
not borrow the demo's database, user identity or provider keys. Manual `run.py` uses
`.env.local` and then `.env`, unless `BRON_ENV_FILE` selects one explicit file; its default
port is **9635**. The older development credential opt-in now requires an explicit
`BRON_DEV_API_ENV_FILE` path; it no longer guesses another project's location.

Back up PostgreSQL, the matching `BRON_DATA_DIR` and the original encryption key
together. A code ZIP is not a data backup. Moving source folders must never generate
a replacement key for an existing database. Let PostgreSQL tools manage database
backups; copying the running database directory is not a supported backup method.

## What was preserved from the old layout

The previous outer BRON files and old V3 checkout are retained under
`archive/legacy-workspace/`. The former active checkout's local backups, experiments
and older release ZIPs are in `archive/application-backups/`, `archive/working-files/`,
`archive/validation-history/` and `archive/previous-releases/`. One access-restricted
old validation directory remains ignored under `var/`; it is not application data.
`archive/reorganization-manifest.json` records the moves, and
`archive/pre-reorganization.patch` preserves the two ingestion edits that were already
uncommitted. Historical files were not deleted or treated as new production code.

The active PostgreSQL directory was moved out of V3 before archiving it. Local demo
paths were updated to the current checkout, its own Python environment, `var/postgres`
and `local-tools`. This reorganization does not publish or start the public demo.

## Share and develop

Send the generated ZIP in `dist/`, not a copy of this entire workstation folder. The
package includes source, tests, docs and the compiled interface, and excludes private
configuration, keys, databases, user documents, `.venv`, archives and local tools.
Each colleague gets their own empty database and enters their own provider credentials.

Backend changes belong in `backend/`; restart with the Python stop/start files.
Frontend changes belong in `ui/`; rebuilding needs Bun. Do not edit generated `webui/`
files. Tests live in `checks/` and `ui/src/**/*.test.*`. See
[Contributing](../CONTRIBUTING.md) and [the code map](CODE_MAP.md).

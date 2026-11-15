# BRON 4

BRON searches a document collection, writes a Dutch answer, and links its claims to the original source passages. It combines word search, meaning search and graph connections, then selects evidence and reviews the answer.

**Current version: 4.3.0.** This repository is the source of truth for new releases. Future versions use Git commits and tags; do not create another copied version folder. The interface supports Dutch and English.

[Open the BRON demo](https://bron.knwittenberg.workers.dev/webui/) — verified SCP, PBL or UU sign-in, subject to the configured Cloudflare Access policy. The demo depends on its Windows host staying awake and online.

Choose **Snel / Quick** or **Kan wachten / Can wait** when adding files or folders. Quick uses the regular API; Can wait uses supported OpenAI Batch models at Batch pricing. Each Batch round has a 24-hour window and a report can require several rounds. Both start uploading immediately. Open **Verwerking** to follow real progress, capacity waits and the next status check. Two isolated workers share provider capacity while completed work survives restarts. Existing indexes remain available. See [ingestion and recovery](docs/INGESTION.md).

## Start here

| I want to… | Open |
| --- | --- |
| Run my own copy and try my first question | [Step-by-step handout](docs/GETTING_STARTED.md) |
| Understand the whole system | [Architecture in simple words](docs/ARCHITECTURE.md) |
| Open the visual overview | [Standalone HTML](docs/architecture.html) · [one-page PDF](docs/architecture.pdf) |
| Compare all tested feature options | [76-row experiment table](docs/experiments/all-experiments.md) · [searchable HTML](docs/experiments/experiments.html) |
| Run or host BRON | [Deployment](DEPLOYMENT.md) · [Windows Cloudflare demo](docs/DEMO.md) |
| Manage users and collection permissions | [Administration](ADMINISTRATION.md) |
| Change the code or make a release | [Contributing and releases](CONTRIBUTING.md) · [changelog](CHANGELOG.md) |
| Find a component or earlier decision | [Code map](docs/CODE_MAP.md) · [research history](RESEARCH_HISTORY.md) |
| Understand what is excluded from Git | [Repository privacy](SECURITY.md) |

GitHub displays Markdown and PDFs. To use either interactive HTML page, download its file and open it in a browser, or clone this repository and open it locally. The experiment table includes its own data and search; BRON does not need to be running. The [documentation index](docs/README.md) connects all guides.

## What is included

- FastAPI backend and PostgreSQL storage for collections, permissions, personal chats and usage.
- React interface for asking questions, managing collections, following background document processing, viewing sources and exploring the graph.
- Retrieval, evidence selection, calculations, answer generation and source review.
- Optional research settings, tests, build instructions and code-only release tooling.
- Summarized experiment results, including negative results and token accounting limits.

Documents, indexes, database dumps, chat histories, model responses, user accounts, API keys and local configuration are **not included**. A fresh install starts with an empty collection. Restore an authorized backup or import your own documents.

## Run a fresh installation

**Windows: double-click `Start-BRON.vbs`.** BRON opens its local setup window in your browser, guides you through prerequisites and PostgreSQL, then opens the first-run provider/model/API dialog. Later starts reuse your settings and reopen the existing app. `Start-Local.cmd` is the console fallback. Wait until document processing and answers have finished, then double-click `Stop-Local.cmd` to stop the local instance.

You need Python 3.12 or 3.13 and a running PostgreSQL 17 installation. The release ZIP includes the built interface; a source download also needs Bun. Setup installs application dependencies and creates a dedicated database/role from the PostgreSQL administrator credentials, or connects to an existing database. The administrator password is not saved. The local app uses **http://127.0.0.1:9636/webui/**, `.env.starter` and `var/local-starter/data`, separately from the public demo. Follow [Getting started](docs/GETTING_STARTED.md).

The provider window offers OpenAI or an OpenAI-compatible Chat Completions API, a model, endpoint and encrypted personal key. Embeddings have their own endpoint/model/key settings. **Testen en opslaan** tests both services before saving; this can incur a small API charge. Local hosting does not make external model processing offline.

The commands below build the interface for source installations and shared hosting:

```sh
git clone https://github.com/KevinWittenberg/BRON.git
cd BRON
cd ui
bun install --frozen-lockfile
bun run build
cd ..
```

For hosting, copy `.env.example` to `.env`, fill in your own values, and create `secrets/access.json` from `access.example.json`. Configure Cloudflare Access and the permitted hostname as explained in [DEPLOYMENT.md](DEPLOYMENT.md), then:

```sh
docker compose build
docker compose up -d
```

The app listens on the host's loopback port **9635**. `/health` reports `4.3.0` and checks the database. Publish it only through the authenticated proxy described in the deployment guide. For a direct Python setup, configure the database URL, encryption key and identity settings before `python -B run.py`. [Local setup and checks](CONTRIBUTING.md#local-setup-and-checks) lists the commands.

## What the answer pipeline does

Question → search plan → possible passages → selected evidence → optional checked calculation → draft → reviewed answer with source links.

The graph helps find original passages. Its generated concept descriptions are not treated as source evidence. New uploads extract text; automatic OCR and visual chart/table interpretation are not enabled. Review improves many answers but does not guarantee correctness. See the [architecture](docs/ARCHITECTURE.md) and [measured results](docs/experiments/README.md).

## Releases and data

Use a branch and pull request for changes; tag reviewed release commits as `vX.Y.Z`. Git preserves application source and documentation. It does not back up the database, originals or encryption key. Keep those in a separate, controlled backup and retain the key needed to restore encrypted provider credentials.

This repository retains upstream notices in [ui/LICENSE](ui/LICENSE) and [vendor/README.md](vendor/README.md). It does not grant new rights to third-party documents or dependencies.

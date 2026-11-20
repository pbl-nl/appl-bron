# Development and releases

[Home](README.md) · [Documentation](docs/README.md)

## Git workflow

`main` is the reviewed release line. Make changes on a short branch, run the relevant checks, and use a pull request. Release commits are tagged `vX.Y.Z`; do not create more `versions/` folders. The initial import is `v3.5.0`. The top-level BRON folder is the active checkout; older local copies are excluded under `archive/`. See [Project structure](docs/PROJECT_STRUCTURE.md).

Use GitHub's no-reply address for commits if you do not want a personal email in Git history. Do not force-push release history or move an existing tag.

## Local setup and checks

Use Python 3.12 or 3.13 and PostgreSQL 17. For guided setup run `start_bron.py` from your Python IDE; no shell scripts or environment activation are needed. Select the generated `.venv/Scripts/python.exe` interpreter for subsequent backend development on Windows. The commands below are the manual route for environments that allow a shell. Configure `.env.local` with `BRON_DATABASE_URL`, a Fernet `BRON_ENCRYPTION_KEY`, and the explicit loopback-only `BRON_DEV_USER`. Only opt into a shared model credential deliberately. Tests use stubbed provider calls; the database test role must be allowed to create disposable test databases.

```sh
python -m venv .venv
python -m pip install -r requirements.txt
python -c "from pathlib import Path; Path('var').mkdir(exist_ok=True)"
python -B -m unittest discover -s checks -p 'test_*.py'
cd ui
bun install --frozen-lockfile
bun test
bunx tsc --noEmit
bun run build
cd ..
node --test scripts/worker.test.mjs
```

Use the virtual environment's Python executable explicitly, or select it in your IDE. `start_bron.py` creates and uses it automatically. Optional Windows scripts delegate to the same starter. PostgreSQL must already be running. `python -B run.py` remains the separately configured manual development entry point on port 9635; `start_bron.py` uses `.env.starter` and port 9636. Stop before moving an installation; recreate its `.venv` on a new machine instead of copying dependencies.

`BRON_ENV_FILE=/absolute/path/to/deployment.env` selects one explicit configuration file without loading `.env.local`. The demo launcher uses this to avoid carrying a development identity into the public app. An already-set process environment still takes precedence; do not launch production from a development-configured shell.

For test changes, use the [targeted test review](docs/TEST_SUITE_REVIEW.md): exercise
observable behavior, use real PostgreSQL for storage contracts, and stub external
providers. Show which plausible failure a regression detects. Historical experiment
checks should be run explicitly rather than counted as application coverage.

## Before a release

1. Update the version in `backend/version.py`, `ui/package.json`, `compose.yaml` and version checks in the Windows demo scripts. `package_hosting.py` derives its archive version from `backend/version.py`. Record behavior and validation in `CHANGELOG.md` and `docs/RELEASE_CHECKS.md`.
2. Run backend/authentication tests, UI tests/typecheck/build and applicable proxy checks. Keep live benchmark costs separate from functional tests.
3. Stage only intended source and documentation changes. Run `python scripts/check_repository.py` and review `git diff --cached --stat` and `git diff --cached`.
4. Build with `python package_hosting.py` after staging intended new files and deleted paths. Inspect the archive and manifest. Validate first-run setup and collection flow in a browser, including visual/output confirmation. Commit, push, and tag the reviewed commit. Keep release tags immutable.
5. Back up the database, original-file volume and encryption key separately. Deploy the tagged source with private configuration, then check `/health`, anonymous rejection, a real login, a question and a source link.

For a local handoff before committing, `python package_hosting.py --working-tree`
includes new non-ignored source without changing the Git index. Review and scan those
files, and label the ZIP as a local working copy. Published releases still follow the
staged, reviewed and tagged process above.

Do not treat a passing login page as proof that answering works. Do not change experimental defaults based on a single favorable example; retain denominators, costs and negative results in the experiment record.

## What belongs in Git

Code, deterministic test fixtures, dependency manifests, documentation and aggregate experiment summaries belong here. Secrets, real user records, provider transcripts, uploaded files, indexes, database backups, runtime logs and dependency folders do not. The ignore rules and staged-content checker support review; they are not a substitute for it.

The [release workflow](docs/RELEASE_AUTOMATION.md) validates PRs and publishes the compiled ZIP and immutable version tag only after checks pass on main.

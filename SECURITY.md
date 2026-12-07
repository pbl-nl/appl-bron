# Repository privacy and access

[Home](README.md) · [Documentation](docs/README.md)

The repository contains application source and summarized research, not a copy of the working computer. `.gitignore` excludes environment files, `secrets/`, `var/`, logs, database files/dumps, backups, generated builds, installed dependencies and raw refactor/replay records.

Before pushing, run `python scripts/check_repository.py`. It examines the staged Git content for forbidden paths, large files, credential formats and workstation paths. Review any finding without printing secret values. The initial release was also compared against the locally configured secret values. This is a scoped review, not a guarantee that a pattern scanner can recognize every possible secret.

Real credentials stay in the host's secret configuration. Example files contain placeholders. Test identities and fake credentials in tests are synthetic. Use a no-reply Git author address to keep a personal email out of commit metadata.

Cloudflare Access and BRON's JWT checks protect the public demo. Collection permissions are enforced in PostgreSQL. Never tunnel a development-identity instance, remove the login gate, or publish the database port. The Windows demo launcher checks the version and anonymous rejection before updating the Worker.

Hosted sign-in and account administration use exact email-domain matching: `scp.nl`, `pbl.nl` and `uu.nl` by default. `BRON_ALLOWED_DOMAINS` takes precedence over the legacy single-domain `BRON_ALLOWED_DOMAIN`; empty and wildcard settings fail closed. Configure the matching Cloudflare Access Allow policy separately. The signed Access email must be verified by its identity provider; an explicit `email_verified` claim must be boolean `true`. The standard Access token may omit that claim. Domain membership does not grant administrator privileges or access to another user's private collections.

If a real credential is ever committed, revoke/rotate it first; deleting the visible file does not remove it from Git history. Coordinate history repair and affected access separately. Do not place credentials, personal records or raw conversations in issues or pull requests.

The local launcher creates `.env.starter` with the application database connection and encryption key. PostgreSQL administrator credentials are used during setup and are not saved. Protect and back up this file with the database and originals. Local startup binds to loopback and does not alter the public demo configuration.

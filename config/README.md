# Public application defaults

`pilot-defaults.json` contains the shared query defaults. `entity_resolution_aliases.json`
is the optional research alias registry; collection-specific registries are loaded
from the collection's data folder. Neither file contains user credentials.

Machine settings stay in the conventional, Git-ignored dotenv files at the repository
root: `.env.starter` for `start_bron.py`, `.env.local` for manual development and `.env`
for hosting. Private hosting credentials and identity configuration live in `secrets/`.
See [the storage map](../docs/PROJECT_STRUCTURE.md).

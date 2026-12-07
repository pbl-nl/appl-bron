# BRON interface

[Repository home](../README.md) · [Architecture](../docs/ARCHITECTURE.md) · [Development checks](../CONTRIBUTING.md)

This React interface is derived from LightRAG WebUI and retains its [MIT notice](LICENSE). The active entry point is `src/features/CollectionsApp.tsx`.

```sh
bun install --frozen-lockfile
bun test
bunx tsc --noEmit
bun run build
```

The build writes `../webui/`, which the Python app serves at `/webui/`. Generated assets are excluded from Git and rebuilt from the committed source. For local development, `bun run dev` opens Vite on loopback port 5173 and proxies API calls to BRON on port 9635. The backend must already be running.

Do not place provider credentials in Vite environment variables or browser code. Keys are handled by the authenticated backend and encrypted storage.

# BRON 4 cleanup record

The active Git checkout was audited. No byte-identical tracked files were found. Runtime documents, databases, backups, private configuration and the outer historical workspace were retained.

Removed nine obsolete frontend files:

- `ui/env.development.smaple` and `ui/env.local.sample`: advertised environment variables were never read by the application or Vite configuration.
- `ui/public/favicon.png` and `ui/public/logo.svg`: unreferenced legacy assets; active SCP artwork and notices remain.
- `ui/src/api/demo.ts`, `ui/src/api/demo.test.ts`, `ui/src/components/retrieval/personalChats.ts` and `personalChats.test.ts`: unreachable legacy `/demo` chat path; the current application uses the collection chat API. Active `lib/demoSession.ts` remains.
- `ui/src/types/katex.d.ts`: declaration for an unimported mhchem module.

Removed the Sonner-only Vite transform (dependency absent), unused Vite environment declarations, a duplicate ignore rule and the old sibling-project language-detector fallback. `langdetect` is installed from `requirements.txt`; its regression check passes.

Fixed release packaging so an extracted source download retains scripts, docs and desktop launchers. The archive version comes from `backend/version.py`; private/runtime paths are rejected and a SHA-256 manifest is verified. Three packaging regressions cover these behaviors.

Updated current startup/provider/recovery documentation. Research modules remain active optional features; the experimental results, architecture exports and third-party notices remain. Hosting assessments from 10 November are marked historical. Current validation is in [Release checks](RELEASE_CHECKS.md).

## Current interface cleanup

The collections app no longer initializes the original LightRAG router or graph store. An import/export reference audit, including tests and build entry points, identified the obsolete subtree:

- Removed `ui/src/services/navigation.ts`: its `setNavigate` initializer had no callers; attempted login navigation was a no-op. Current collection authentication and session-expiry handling remain.
- Removed `ui/src/stores/graph.ts`: only the obsolete navigation cleanup referenced it. The active `CollectionGraph.tsx` owns its graph state.
- Removed `ui/src/stores/state.ts`: no active code called its health check or auth actions. Its sole UI consumer subscribed to an initial timestamp that never changed; that subscription was removed.
- Pruned 26 unused original LightRAG API methods, 20 associated types and two error constants from `ui/src/api/lightrag.ts`. Query/streaming, source, context, input-security and collection authorization paths remain.
- Removed 23 unreferenced constants, including obsolete graph styling, health polling and an unsupported legacy upload-format list.
- Removed `minisearch` and `react-router-dom` and updated the lockfile. Their only consumers were the obsolete graph store and router type.
- Removed the unused Arabic, French and Chinese locale resources after restricting the interface to the requested Dutch and English choices. Existing supported language choices are migrated and retained.

Optional research features, graph exploration, saved conversations, runtime files and the outer historical workspace are retained. This cleanup reduces code and dependency surface; it does not claim a measured query-latency gain by itself. Current performance measurements are in [Performance](PERFORMANCE.md).

## Focused follow-up, 15 November 2026

- Renamed the frontend package to `bron-webui` and its production chat screen from `RetrievalTesting` to `QueryChat`; imports and the code map follow the new names.
- Removed `evidence_candidates.py`: its `complete_candidates` function has no callers or imports in the active repository. Source preview and passage selection remain in their active modules.
- Removed the unused `randomColor`, `throttle` and session-invalidation subscription helpers after checking all frontend references. Session validity handling remains active.
- Restricted the Vite development proxy to the current `/health`, `/api` and `/pilot` route families; removed retired standalone LightRAG routes.
- Corrected the stale demo version reference and old local port in source-link tests.

The tracked-file hash scan found no byte-identical nonempty files. All production frontend modules remain reachable from the application entry point. Historical research archives and compatibility storage keys were retained.

Validation: 62 interface tests (1053 assertions), 21 focused retrieval/package tests, frozen dependency installation, TypeScript and production build passed.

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

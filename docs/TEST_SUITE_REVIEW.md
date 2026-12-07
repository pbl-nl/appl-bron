# Targeted test-suite review — 15 November 2026

Reviewed `feature/reliable-ingestion` at `b29ab94`, including the new ingestion,
Batch, provider pacing and launcher work. This update changes tests and guidance;
it does not change application behavior or release a version.

## Assessment

The suite already has valuable tests: real HTTP authorization and PostgreSQL
storage, two real worker processes, SDK transport fixtures, interrupted ingestion,
Batch recovery and usage accounting, source arithmetic and citation validation,
and delayed UI requests after a collection switch. Keep these. A mock at an
external model boundary is appropriate; a mock that supplies the behavior under
test is not evidence that the behavior works.

The main weaknesses are at boundaries, rather than a general excess of trivial
tests. The retrieval fixture filters rows itself, hiding broken SQL predicates.
The successful ingestion test previously claimed atomicity without inducing a
failure inside publication. The streaming fixture delivered its whole answer in
one chunk. Static markup tests check rendering, not clicks or request lifecycles.

## Changes in this commit

| Gap | Targeted change | Failure it should expose |
| --- | --- | --- |
| Database retrieval | Real PostgreSQL rows, distinct cosine scores, stronger excluded matches, foreign collection/namespace rows, entity duplicates | Wrong scope before top-k, reversed/dot-product ranking, ignored threshold, duplicate entities |
| Partial publication | Database trigger rejects the final job update; assert all index writes, document status and revision roll back, then retry successfully | Missing transaction or premature publication; inconsistent source IDs |
| Worker ownership | Expire a lease, reclaim the same job with a new worker, attempt both stale publications, publish with the new owner | Old workers publishing after expiry or takeover |
| Answer transport | Partition the same NDJSON into one-byte, seven-byte and whole-message chunks; include Unicode, empty lines and final metadata without a newline; truncate a separate response | Lost/duplicated answer fragments, broken UTF-8, lost citations, silently accepted truncation |
| False assurance / pruning | Remove two prompt-substring assertions; check immutability of the actual normalization input; name the ingestion success test accurately | Wording tests and assertions on untouched fixture objects passing without proving the intended contract |
| Historical experiment | Move the rejected text-preview prototype test to `checks/experiments_previews/` | Avoid treating an inactive experiment as production regression coverage; preserve replay |

The real database tests supplement the fast retrieval composition tests. No new
test framework, production dependency or broad snapshot suite is needed.

## Validation

| Check | Result |
| --- | --- |
| Backend discovery (`python -B -m unittest discover -s checks -p 'test_*.py'`) | 333 run: 332 passed, 1 pgvector skip; 240 seconds |
| Authentication (`python -B -m unittest checks.test_access_auth`) | 9 passed |
| Interface (`bun test` from `ui`) | 63 passed |
| TypeScript (`bun --bun node_modules/typescript/bin/tsc --noEmit`) | Passed |
| Interface production build (`bun run build`) | Passed |
| Proxy (`bun test scripts/worker.test.mjs`) | 3 passed; Node's runner was blocked by local Windows `EPERM` before loading the test |
| Archived preview regression (command below) | 1 passed |

Nine process-local mutations were checked against the new database tests. Each
produced assertion failures with no test-harness errors: removing the chunk
allowlist, collection filter or namespace filter; reversing ranking; replacing
cosine similarity with a dot product; ignoring the similarity threshold; removing
the publication transaction; accepting an expired lease; and accepting the
previous worker after takeover. The normal implementation passes. Production
files were not edited for these probes. This is evidence for these specific fault
cases, not a whole-suite mutation score.

The pgvector test explicitly skips when the extension is unavailable; the ordinary
PostgreSQL fallback always runs. Current local PostgreSQL and CI's `postgres:17`
image do not install pgvector, so this update does not claim to validate that path
on those systems. Both implementations run the same contract when it is installed.

The historical preview check remains runnable explicitly:

```sh
python -B -m unittest discover -s checks/experiments_previews -p 'test_*.py'
```

## Next targeted improvements

1. Add one browser workflow: upload a tiny synthetic report, wait for availability,
   ask a scoped question, open its citation, and change collections while a request
   is pending. Use controlled model responses and the real app/database. This
   covers the remaining composition gap beyond static rendering and module tests.
2. Run the pgvector contract in a CI job with the extension installed before relying
   on that deployment path; retain the forced-fallback contract there too.
3. Keep answer-quality evaluation separate from deterministic software tests.
   Retain per-question retrieval, prompts, model/settings, scores and judge versions
   for BRON/PathRAG comparisons. Previously inspected DocBench examples are useful
   regressions, but are no longer an unseen quality evaluation set.

## Basis for test selection

- [Google: test behavior, not implementation](https://testing.googleblog.com/2013/08/testing-on-toilet-test-behavior-not.html):
  exercise observable contracts and allow harmless internal refactors.
- [Playwright best practices](https://playwright.dev/docs/best-practices): test
  user-visible outcomes, isolate tests, and control third-party dependencies.
- [Hypothesis: stateful tests](https://hypothesis.readthedocs.io/en/latest/stateful.html):
  test sequences and invariants where useful; simpler cases do not require a state machine.

For a new regression, state the failure it catches and show that a plausible broken
implementation fails it. Prefer small examples with independent expected results;
do not duplicate the production algorithm in the test oracle. Test counts and
passing snapshots alone are not measures of fault detection or answer quality.

# Offline bibliographic metadata component experiment

See [the report](../../docs/experiments/metadata-layer-2026-11-15.md). This is a known-corpus diagnostic, not a model benchmark or automatic metadata-extraction evaluation.

- `corpus.json`: manually curated public bibliographic facts, verified against own PDF title/colophon pages and SHA-256; no questions.
- `questions.json`: 31 source-audited development questions, gold answers and 70 source-page/span atoms. Evaluator-only.
- `protocol.json`: frozen before rankings, including hashes of inputs, scorer and production retrieval modules.
- `experiment.py`: six offline arms using production `LexicalIndex` and `PassageIndex`; network disabled, no embeddings/models/answers.
- `results.json`: all 372 arm/question/budget records and summaries; no document text or provider output.
- `diagnose.py` / `diagnostics.json`: explicitly post-run report-ID and page-sensitivity diagnostics; original results unchanged.
- `verified_bibliography.py`: experimental resolver contract, default off, scope/hash-bound, whole source bundles under 4000 tokens, returns evidence rather than an answer. This is not itself the production adapter.

## Replay

Use BRON's installed Python environment. Supply the original public PDF directory and frozen indexed chunk JSON (565 input chunks; 529 canonical source chunks retained). Both are verified against the protocol. Source PDFs, existing index snapshots and private runtime data are intentionally not distributed in this folder. A fresh reindex can differ and requires a new experiment; downloading PDFs alone does not reproduce the old chunk boundaries.

```sh
python checks/experiments_metadata/experiment.py run --corpus-dir PATH_TO_PUBLICATIES --chunks-file PATH_TO_SOURCE_CHUNKS_JSON --output checks/runtime/metadata-replay.json
python checks/experiments_metadata/diagnose.py --corpus-dir PATH_TO_PUBLICATIES --chunks-file PATH_TO_SOURCE_CHUNKS_JSON
python -m unittest discover -s checks/experiments_metadata -p 'test_*.py' -v
```

Create `checks/runtime` first when using that replay destination. Never overwrite the frozen protocol/results. `freeze_corpus.py` verifies manually prepared source labels; it is not a learned author extractor. To study new extraction rules or questions, start a separate versioned experiment and freeze it before examining ranking outcomes.

The runtime adapter must be more conservative than this diagnostic router: ambiguous titles, substantive questions mentioning authors, missing/unverified metadata and inaccessible documents must fall back to the ordinary pipeline. The evidence still needs normal generation, citation checks, review and audit.

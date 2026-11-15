# Performance and batching

[Documentation](README.md) · [Architecture](ARCHITECTURE.md) · [Release checks](RELEASE_CHECKS.md)

The changes reduce repeated API requests while keeping source text, model prompts and index contents intact. Offline measurements below use deterministic providers; they are not predictions of live-provider throughput.

## Resumable execution and isolated workers (4.3)

Completed extraction and provider responses now survive a worker restart. A PostgreSQL fixture through the real SDK and LightRAG verifies that a second execution needs no additional requests or usage records and publishes the same canonical chunks, graph and vectors. Unknown in-flight outcomes are held for explicit recovery. Malformed paid responses are recorded but cannot become successful checkpoints.

Two independent, warmed LightRAG processes processed the same synthetic 96-entity fixture with 200 ms simulated API latency:

| Execution | Two-report duration |
| --- | ---: |
| Serial | 3.089 s |
| Two isolated processes | 1.667 s |

The four resulting canonical index fingerprints match. This 1.85× result establishes useful overlap under simulated latency. It does not establish a live speed multiplier, representative-report cost reduction or a chat latency guarantee. A separate test starts the production supervisor and two real workers against disposable PostgreSQL and a loopback provider, verifies overlapping extraction and both published indexes, then checks process/connection cleanup.

Batch feasibility uses a multichunk fixture with follow-up extraction, merge summarisation and all three vector namespaces. Recorded request bodies and canonical outputs match the regular route. Persisted extraction ordering supports replay under a later wall clock. Wide-frontier coverage exercises more than 128 graph vectors and both input-count/token splitting, so independent work is discovered together instead of one small API batch per external round.

```powershell
.venv\Scripts\python.exe -B -m checks.benchmark_ingestion_workers
.venv\Scripts\python.exe -B -m unittest checks.test_ingestion_recovery checks.test_ingestion_batch checks.test_batch_lifecycle checks.test_ingestion_worker_database checks.test_provider_gateway
```

`provider_attempts` records endpoint/model/stage, outcome, estimated tokens, provider time, in-process queue time and deferral events without request content. Quick language-model calls distinguish extraction and merge phases. `queue_ms` excludes time between durable scheduled attempts; use report wall time and saved wait reasons alongside it. Token accounting distinguishes Batch and regular usage, and is not a monetary invoice.

## Report ingestion

LightRAG 1.4.9.3 normally waits for a separate vector upsert while holding a graph-entity lock. Relations sharing an entity can therefore serialize many one-item embedding calls. Increasing the document-worker count does not fix that bottleneck and conflicts with LightRAG's process-wide pipeline.

BRON keeps one report in each worker's pipeline at a time. Within its fresh temporary workspace, `DeferredGraphVectors` collects the final entity and relation records, then embeds them in groups of up to 64, with at most two regular batches in flight. Vector files must be successfully saved before the PostgreSQL index is committed. Failure or cancellation discards the temporary index but retains verified checkpoints for replay. The interface shows a separate **search-vector** phase with a measured count.

The comparison uses one chunk, 96 entities and 95 relations sharing a central entity, with 20 ms simulated latency per provider request. Tokenizer/import caches are warmed before both variants.

| Measurement | Previous writes | Batched writes |
| --- | ---: | ---: |
| Embedding requests | 192 | 5 |
| Embedded texts | 192 | 192 |
| LLM requests | 2 | 2 |
| Maximum concurrent embedding requests | 2 | 2 |
| Measured fixture duration | 4.892 s | 0.504 s |

The saved graph, all three vector namespaces and source metadata have the same fingerprint after excluding operational timestamps. This demonstrates reduced request overhead and preserved fixture output; it is not a prediction of live report duration or answer quality. Live gains depend on document structure, extraction time, provider latency and rate limits.

Reproduce from the repository root:

```powershell
.venv\Scripts\python.exe -B -m checks.benchmark_ingestion --entities 96 --latency 0.02 --compare
.venv\Scripts\python.exe -B -m unittest checks.test_ingestion_batching checks.test_ingestion_concurrency checks.test_ingestion_progress
```

The regression tests also cover failed embedding calls, failed vector persistence, cancellation, retries and cleanup of temporary namespaces.

## Questions

Text retrieval and graph seeding can ask for embeddings of the same search query. A provider now reuses exact input within that single operation, bounded to 128 entries. Concurrent repeats share the result. There is no cache shared across users, questions or ingestion jobs, and returned arrays can be changed by callers without corrupting the cached vectors.

The test exercises the real `EvidenceRetriever.search` and `graph_sources` call sites: two identical embedding requests become one, with one usage record. Three concurrent identical requests also become one. These call-count results do not establish a total answer-latency improvement.

Outgoing embedding inputs are split into batches of at most 64 items and 64,000 aggregate tokens. An individual input over the batch token limit is rejected before a network call; text is never truncated. The configured provider's own per-input limits still apply. Provider results are checked for complete indexes, finite values and the configured 1536 dimensions.

```powershell
.venv\Scripts\python.exe -B -m unittest checks.test_provider_embeddings
```

## Ordinary batching versus a provider Batch API

Quick uses normal embedding requests containing multiple inputs. Can wait submits durable [OpenAI Batch](https://developers.openai.com/api/docs/guides/batch) frontiers, with separate queue capacity and pricing. Each external round has a 24-hour window; dependent extraction/merge/vector stages can require several rounds. No worker or database transaction is held while waiting. It is a cost/urgency choice, not an interactive latency promise. See [operation and recovery](INGESTION.md).

## Browser startup assets

The main compiled JavaScript entry decreased from 2,336,721 to 833,786 bytes. Administration, collection graphs and provider settings load when opened; Mermaid and syntax highlighting load only for the corresponding answer content. This measures the entry asset, not total application bytes or wall-clock startup time. Loading a previously unopened feature still requires its deferred assets.

## Cleanup

The original, unused LightRAG router, health/auth store and graph store were removed with their unused API methods, constants and dependencies. The current collections, graph and authentication paths remain. See the [cleanup record](CLEANUP_V4.md) for the reachability evidence. This reduction is not included as a measured speed gain in the tables above.

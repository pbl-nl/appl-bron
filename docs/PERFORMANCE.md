# Performance and batching

[Documentation](README.md) · [Architecture](ARCHITECTURE.md) · [Release checks](RELEASE_CHECKS.md)

The changes reduce repeated API requests while keeping source text, model prompts and index contents intact. Measurements below use deterministic providers, not paid live API calls.

## Report ingestion

LightRAG 1.4.9.3 normally waits for a separate vector upsert while holding a graph-entity lock. Relations sharing an entity can therefore serialize many one-item embedding calls. Increasing the document-worker count does not fix that bottleneck and conflicts with LightRAG's process-wide pipeline.

BRON keeps one report in that pipeline at a time. Within its fresh temporary workspace, `DeferredGraphVectors` collects the final entity and relation records, then embeds them in groups of up to 64, with at most two batches in flight. Vector files must be successfully saved before the PostgreSQL index is committed. Failure or cancellation cancels outstanding work and discards the incomplete attempt. The interface shows a separate **search-vector** phase with a measured count.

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

The implementation uses normal embedding API requests containing multiple inputs. It does not submit offline Batch API jobs. OpenAI's [Batch API](https://developers.openai.com/api/docs/guides/batch) has a 24-hour turnaround window, so it is a separate option for offline bulk work rather than an interactive latency improvement. Supporting it would require durable job submission, result collection and recovery across indexing stages.

## Browser startup assets

The main compiled JavaScript entry decreased from 2,336,721 to 833,786 bytes. Administration, collection graphs and provider settings load when opened; Mermaid and syntax highlighting load only for the corresponding answer content. This measures the entry asset, not total application bytes or wall-clock startup time. Loading a previously unopened feature still requires its deferred assets.

## Cleanup

The original, unused LightRAG router, health/auth store and graph store were removed with their unused API methods, constants and dependencies. The current collections, graph and authentication paths remain. See the [cleanup record](CLEANUP_V4.md) for the reachability evidence. This reduction is not included as a measured speed gain in the tables above.

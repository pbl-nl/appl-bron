# Ingestion and recovery

[Home](../README.md) · [Performance](PERFORMANCE.md) · [Release checks](RELEASE_CHECKS.md)

## Adding files

Choose a mode above the existing file/folder controls. The choice applies to that upload, including server-folder imports, and is retained on retry.

| Mode | Behaviour |
| --- | --- |
| **Snel / Quick** | Regular API, processed as capacity becomes available. Default for existing and new jobs. |
| **Kan wachten / Can wait** | OpenAI Batch pricing. Each dependent processing round has a 24-hour window; the whole report can take longer than a day. Upload starts immediately. |

Batch currently supports direct OpenAI `gpt-6-luna` and `gpt-6-sol` with `text-embedding-3-small` or `text-embedding-3-large`, producing the existing 1536-dimensional vectors. Unsupported routes explain why the option is disabled. The key also needs access to Batch and Files; a permission failure becomes an actionable report error. BRON never silently changes processing mode, model or provider.

**Verwerking / Processing** shows queued, processing, waiting, available and action-needed counts. A report keeps its measured stage progress while waiting. The next Batch status check is not a predicted completion time. Source titles and contents retain their original language when the interface language changes.

## Restart and retry

The launcher owns two independent ingestion workers by default. The API process initializes the database schema before spawning them; workers and replacements connect without repeating migrations against active jobs. Closing the browser does not stop them. Cleanly stopping BRON cancels local work; verified extraction and model results remain private to the job. On restart, BRON rebuilds the temporary LightRAG index from those results and sends only missing requests.

Submitted batches continue at OpenAI while BRON is closed. BRON must run again to retrieve results and submit dependent stages. A completed index is published in one transaction after validating document existence and current worker ownership.

If a connection is lost after dispatch, BRON may not know whether the provider charged for the request. It shows **Action needed** rather than automatically repeating it. **Try again** explicitly acknowledges possible extra costs for uncertain regular requests. Batch retries first reconcile the recorded submission intent; they never blindly resubmit an ambiguous batch.

Changing credentials requires an explicit retry. Changing document/model/prompt settings invalidates checkpoints and starts a new processing attempt after that acknowledgement. Completed responses remain reusable when the input contract is unchanged. Credit and permission failures remain distinct from capacity waits.

## Capacity settings

All API clients, including provider connection tests, use one gateway. PostgreSQL coordinates processes sharing the installation database. Without explicit rules, credentials conservatively share an endpoint/model budget; BRON does not infer an organisation or project from a key. Provider limit headers refine those defaults. Requests reserve estimated input and configured output capacity before dispatch; billed usage is recorded separately.

| Environment variable | Default | Purpose |
| --- | ---: | --- |
| `BRON_INGESTION_WORKERS` | `2` | Separate ingestion processes; 1–8 supported. Increase only after measuring. |
| `BRON_PROVIDER_RPM` | `120` | Initial requests/minute per endpoint/model. |
| `BRON_PROVIDER_TPM` | `300000` | Initial tokens/minute per endpoint/model. |
| `BRON_PROVIDER_HEADROOM` | `0.9` | Fraction of capacity used by the pacing controller. |
| `BRON_PROVIDER_FAIR_WAIT` | `5` | Seconds before an eligible waiting report ages ahead of newly arriving chat requests. This is not an end-to-end latency guarantee. |
| `BRON_PROVIDER_QUOTA_RULES` | `[]` | Explicit shared quota groups. All matching group budgets must admit a request. |
| `BRON_BATCH_ENABLED` | `1` | Set `0` to stop new submissions; existing submitted work remains recoverable. |
| `BRON_BATCH_QUEUE_TOKENS` | `100000` | Conservative local cap on queued Batch input tokens per model, shared across credentials. Actual provider limits still apply. |

An example quota rule is `{"endpoint":"https://api.openai.com/v1","model":"gpt-6-luna","group":"research-project","rpm":120,"tpm":300000}` inside the rules array. Use the same group for models sharing a provider limit. Add broader matching groups where organisation/project limits overlap. Configure limits from the provider dashboard; separate installations and other applications require allocated capacity or a common coordinator.

## Persistence and boundaries

- `ingestion_checkpoint.py`: extracted text and exact request responses, hashed against the input contract; known response and usage are saved together.
- `ingestion_stages.py`: retains upstream extraction order and timestamps so subsequent merge prompts remain stable on replay.
- `ingestion_batch.py`: durable submission intents, complete frontier discovery, polling, partial-result recovery and remote file cleanup.
- `provider_gateway.py`: regular capacity reservations, cooldowns, retry classification and content-free attempt telemetry.
- `ingestion_worker.py`: process ownership, crash restart and shutdown.

Checkpoints contain document-derived content and belong in the existing private database backups, never in source releases. Job deletion removes them and prevents late publication. Remote batch cleanup retains only the encrypted credential context it needs until cleanup succeeds.

Usage rows distinguish regular and Batch execution. The provider account remains authoritative for charges. Attempt telemetry records actual in-process queue/provider time and deferral events; scheduled waiting between attempts is not measured by `queue_ms`. Compare total report readiness and chat latency separately.

No cross-installation coordinator, arbitrary compatible-provider Batch route, or switching mode after submission is included. Batch requests are grouped within each job and ready endpoint/model stage; documents are not pooled into one external batch. Regular and Batch execution preserve the same chunking, prompts, embeddings and source attribution.

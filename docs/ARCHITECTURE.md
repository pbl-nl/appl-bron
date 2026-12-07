# BRON in simple words

[Home](../README.md) · [Documentation](README.md) · [Visual overview](architecture.html) · [One-page PDF](architecture.pdf)

| Step | In | What it does | Out |
| --- | --- | --- | --- |
| Choose sources | Question, selected files, recent chat | Check access and keep relevant history | Allowed files and useful chat context |
| Plan searches | Question and context | Make search phrases and list requested points | Clear question and search plan |
| Find possible evidence | Search plan and allowed files | Match words, meanings, graph links and existing tables | Ranked candidate passages with source IDs |
| Choose what to read | Short candidate previews | AI checks relevance again: the reranker | Selected IDs and points still missing |
| Build reading pack | IDs and original text | Fit passages, labels and tables within the limit | Evidence with citation IDs, titles and pages |
| Calculate if asked | Request, source values and units | Validate a sum, difference or mean | Checked result or no calculation |
| Write draft | Question and evidence | Write a Dutch answer | Draft with citations |
| Review and show | Draft and the same evidence | Review claims and check citation/number format | Answer and source links, or a clear failure |

## What comes from the graph?

Search phrases find up to eight starting concepts (entities). BRON follows source-linked connections, normally at most three links and up to 18 routes. Those routes provide original text-block IDs. BRON fetches the corresponding passages and source details. The answer receives original evidence, not generated graph descriptions.

## Before questions

Uploaded files → text extraction → LightRAG indexing → text blocks, concept links and meaning vectors → PostgreSQL and original files. A vector is a number list used to match meaning. New uploads do not automatically receive OCR, chart reading or visual footnote interpretation.

## Interface and settings

The header language selector switches the interface between Dutch and English and remembers the choice in this browser. It changes labels, controls, status messages and setting explanations. Source documents, titles, quoted passages and generated answer text keep their original language. The answer-generation policy is unchanged.

Each settings dropdown explains the currently selected option immediately below the control.

## Optional settings

Metadata adds source labels. Structured context adds nearby headers or notes. Adaptive context searches once more for a missing point. Other options change search wording, merge similar results, match aliases, limit chat history, clarify an ambiguous question, handle dates, keep short tables together or reserve method passages. They are not all better in the tests; see the [complete experiment table](experiments/all-experiments.md).

## Processing and performance

One report enters LightRAG's shared indexing pipeline at a time; other reports remain queued while existing collections can be queried. Each attempt has separate temporary storage, so retries cannot reuse a failed attempt's in-memory state. Per-report status shows the stage, measured fragment progress, elapsed time, recent activity and a short stage history. Graph merging and saving have named stages without a guessed total percentage.

After graph merging, the final entity and relation vectors are embedded in bounded batches with up to two requests in parallel, then saved before publishing the index. Embedding requests are grouped within the same report or question. A question can reuse identical embedding input within its own request, with no cache shared across requests or users. See [Performance](PERFORMANCE.md) for the call-count measurements and validation limits.

## Supporting parts

Cloudflare Access verifies identity; the app checks collection rights. React provides the interface, FastAPI the API, PostgreSQL the records, and the file volume the originals. Request limits and usage records track model work. The source viewer opens original pages with highlights when available. Default limits are 24,000 evidence tokens and 120,000 model tokens per request; tokens are small text units.

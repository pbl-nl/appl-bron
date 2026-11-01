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

## Optional settings

Metadata adds source labels. Structured context adds nearby headers or notes. Adaptive context searches once more for a missing point. Other options change search wording, merge similar results, match aliases, limit chat history, clarify an ambiguous question, handle dates, keep short tables together or reserve method passages. They are not all better in the tests; see the [complete experiment table](experiments/all-experiments.md).

## Supporting parts

Cloudflare Access verifies identity; the app checks collection rights. React provides the interface, FastAPI the API, PostgreSQL the records, and the file volume the originals. Request limits and usage records track model work. The source viewer opens original pages with highlights when available. Default limits are 24,000 evidence tokens and 120,000 model tokens per request; tokens are small text units.

# Verified bibliography and report links: offline component trial

15 November 2026. **Verified bibliographic metadata recovered missing author source passages in this targeted diagnostic. The flat lookup and typed graph returned identical evidence. This is not a full BRON answer-quality or cost benchmark.**

## What was already known

Passages already belong to reports through PostgreSQL `chunks.document_id`, and concept graph nodes/edges already point back through source chunk IDs. The proposed passage/report relation is therefore partly existing provenance, not a previously absent link. No isolated systematic author/report-layer evaluation was found in the earlier experiment record.

Earlier broad metadata results were mixed or negative: a 12-question metadata pilot went from 12 to 10 supported answers with 3.07% more tokens; a bundled structured-context comparison went from 275 to 278 supported answers across 332 questions after recovery, with reserved first attempts equal at 53/60. A six-pair heuristic router kept accuracy unchanged while increasing LLM tokens by 10.2%. These results remain relevant and do not justify universal promotion. See [the experiment table](all-experiments.md), [context notes](context-notes.md) and [research history](../../RESEARCH_HISTORY.md).

## Frozen inputs and design

The trial uses the existing ten public SCP/partner reports: **650 PDF pages, 565 indexed input chunks, 529 canonical chunks and 3248 production passage units**. All original PDF SHA-256 values were verified. The existing documents, vector index and concept graph were not changed. Ten title/colophon pages were rendered with Poppler and visually inspected; person/corporate names were also checked in extracted text.

The [source manifest](../../checks/experiments_metadata/corpus.json) contains manually curated names, roles, titles/aliases, source pages and PDF hashes. It was prepared from source documents, not generated from question answers. This is a trial of using verified metadata, **not evidence of reliable automatic extraction**. A separate agent cross-checked authorship and role conflicts; this is not independent human adjudication.

The [31 frozen questions](../../checks/experiments_metadata/questions.json) cover all ten reports: 12 bibliography/title questions, four cross-report authorship questions, four passage-attribution questions, six substantive controls, three role/conflicting-attribution controls and two unknown-author probes. Seventy gold spans were checked against nominated PDF pages before ranking. These deliberately targeted, known-corpus development questions are not held out.

The six arms are baseline/flat metadata/typed metadata graph, each with the diagnostic router off/on. Both metadata representations contain exactly the same facts. The graph has 3295 nodes and 3289 edges: reports, authors and existing passages, with typed authorship and containment relations. It is separate from BRON's concept graph. Equivalent ordering is intentional so representation alone does not introduce an arbitrary ranking advantage.

Baseline uses the actual production `LexicalIndex` over actual `PassageIndex` units. **It does not execute the complete default BRON pipeline:** no planner, dense retrieval, concept traversal, model reranker, generation or review. With the router off, the metadata lane is fused with lexical results. With it on, explicitly bibliographic queries use source-linked author pages; other queries and missing metadata fall back to lexical retrieval. This keyword router is deliberately simple and more permissive than a production route should be.

All arms have the same 12-passage ceiling and serialized evidence budgets of 2000 or 4000 `cl100k_base` tokens. The [protocol](../../checks/experiments_metadata/protocol.json) was frozen before rankings, including hashes of inputs, scoring code and production retrieval modules. All 372 arm/question/budget records are retained in [results](../../checks/experiments_metadata/results.json). An independent replay produced byte-identical results (SHA-256 `1509deea1ddf8166868f93a367d38432243070dff908d252d697f1c1abe3bcfe`); this is a reproducibility check, not another independent quality sample. Network connections are disabled in the runner: **zero model and zero embedding calls**.

## Component results

Complete evidence means every nominated gold span appears in a selected passage from the specified report and PDF page. It does not mean the generated answer would be correct, complete or properly attributed. The denominator is **29**, because the two unknown-author probes have no positive gold span and are excluded from this metric.

| Evidence cap | Arm | Complete nominated evidence | Mean serialized context tokens, all 31 questions |
| --- | --- | --- | ---: |
| 2000 | Lexical baseline, router off/on | 25/29 | 1955 |
| 2000 | Flat metadata, router off | 28/29 | 1955 |
| 2000 | Typed graph, router off | 28/29 | 1955 |
| 2000 | Flat metadata, router on | 28/29 | 943 |
| 2000 | Typed graph, router on | 28/29 | 943 |
| 4000 | Lexical baseline, router off/on | 27/29 | 3072 |
| 4000 | Flat metadata, router off | 28/29 | 3070 |
| 4000 | Typed graph, router off | 28/29 | 3070 |
| 4000 | Flat metadata, router on | 28/29 | 1507 |
| 4000 | Typed graph, router on | 28/29 | 1507 |

At the 2000-token cap, the added metadata recovers the final-page author list of *Als we het opnieuw mochten ontwerpen*, the author list behind the differently catalogued Participatiewet title, and the original title page needed to check the Edith Josten attribution. At 4000 tokens, the baseline already retrieves two of those three; the remaining gain is the Participatiewet author page. All four cross-report author questions already have complete evidence in the baseline.

The flat and graph contexts are identical in every paired case. This confirms implementation consistency for the same relations; it **does not prove graphs are generally useless**. The experiment does not test a richer semantic metadata graph. Passage-attribution queries use lexical passage retrieval rather than a new graph traversal, so there is no isolated passage-to-report graph benefit claim. Every arm retrieves all required report IDs for all 29 positive-evidence questions; the observed difference is locating useful passages within those reports.

The router reduces serialized context tokens by about 52% at the 2000 cap and 51% at the 4000 cap. These are **context-length reductions only**, not complete-request token savings, money saved or latency gains. The 2979-token serialized bibliography is a local index input and incurs no model charge here. Planning, selection, generation, review and index-construction API costs are absent.

## Failure and attribution checks

The remaining strict failure (`s02`, four values underlying future wellbeing scenarios) occurs in every arm. The correct report is found, but the required source span is not in the selected fragments. The full PDF page 8 also contains the four values, yet retrieving a fragment from that page does not guarantee the list itself was included. A [post-run location diagnostic](../../checks/experiments_metadata/diagnostics.json) allowed the same span on any page of the correct report; the scores stayed unchanged. Original protocol/results were not rewritten.

The source review identified these useful traps:

- Report 3's bibliography credits Edith Josten in its reference to report 10; report 10's own title page lists Alice de Boer, Amber Daniëlle Zegers and Marjolein Broese van Groenou. The gold asks specifically about that own title page, preserving the conflict rather than merging it into an author fact.
- Foreword signatories Karen van Oudenhoven and Charlotte van Hees are not automatically authors. Karen is an author of the crisis essay; she signs other reports' forewords.
- Report 7 lists Peggy Schyns as both an author and a photographer. Excluding every name in photo credits would also be wrong.
- Alice de Boer and Femke de Boer are distinct; publisher SCP and explicit corporate authorship by CPB/PBL/SCP are distinct.

The role-control score records source-span coverage, **not semantic role resolution**. In particular, finding Peggy's name and an `Auteurs` heading somewhere on the source page is weaker than proving their relationship in a generated answer. Unknown-author probes return no invented metadata relation, but fall back to normal lexical evidence. No correct-abstention rate or false-attribution answer rate was measured.

## Scope and next decision

Keep this capability optional. Bibliography lookup has a concrete source-location use here, and a simple flat representation obtains the same results as the typed graph. Production routing should default off, require verified current PDF hashes and authorized document scope, cap complete metadata evidence bundles at 4000 tokens, and fall back for substantive questions mentioning authors, ambiguous titles or missing metadata. It should return ordinary cited evidence through generation/review/audit, never an unreviewed ready answer.

The [resolver prototype](../../checks/experiments_metadata/verified_bibliography.py) and eight contract tests illustrate that interface; the offline router and prototype are not a substitute for the separately reviewed production adapter. Existing production scoping, citation checks and request budgets must remain authoritative.

Before broader promotion, freeze fresh naturally phrased questions, test generic extraction separately, distinguish author identity from mere mentions, and run the full pipeline with the same provider settings and request ceiling across arms. Count all failures/retries and all model stages, embeddings, indexing and judging separately. Include question types that mention authors while asking about findings, and true cross-report reasoning. Neither this selected ten-report trial nor the earlier broad mixed results establish a universal replacement for current retrieval.

Reproduction instructions and input requirements are in [the experiment README](../../checks/experiments_metadata/README.md). Source PDFs, full index snapshots, rendered review pages and private runtime output are not committed here.

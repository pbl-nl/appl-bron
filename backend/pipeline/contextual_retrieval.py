"""Request-local contextual retrieval over the unchanged source index.

Modes allow isolated evaluation. No request mutates shared scope, graph or
embedding arrays. Source context is metadata, never replacement source prose.
"""
from __future__ import annotations

import copy
import json
import re
import time

import numpy as np

from backend.pipeline import evidence_retrieval as er
from backend.pipeline.document_context import DocumentContext, layout_heading_lines
from backend.pipeline.query_planning import bounded_queries, intent_constraints, verified_aliases
from backend.pipeline.temporal_context import available_by, interpret_time, temporal_instruction
from backend.pipeline.conversation_context import select_relevant_history

VERSION = "contextual-retrieval-v3"
PLANNING_ADDITION = """
Behoud getallen, jaartallen, afkortingen, negatie, populatie en vergelijkingsgroepen exact.
Geef maximaal twee complementaire zoekvragen voor afzonderlijke bewijsbehoeften.
Geef ook unresolved_interpretations (lijst) en temporal_intent (tekst); gok geen verwijzing.
De oorspronkelijke vraag heeft een eigen zoekkanaal. Een zoekvraag is geen feit.
"""
SELECTION_ADDITION = """
Geef daarnaast coverage: een lijst {aspect,status,evidence_ids}, maximaal acht onderdelen.
status is covered, partial, ambiguous, conflicting, not_found of not_available_in_scope.
Gebruik alleen aangeboden bewijs-IDs. Covered vereist daadwerkelijk passende inhoud.
Metadata benoemt broncontext; titels/koppen bewijzen de gevraagde inhoud niet vanzelf.
Geef followup_queries uitsluitend voor een concrete ontbrekende, belangrijke bewijsbehoefte.
Gebruik een onvindbaar deel niet als reden om reeds passend gedeeltelijk bewijs te verwijderen.
Onderscheid publicatiedatum van meetperiode. Geef tegenbewijs en dateringen beide ruimte.
"""


def _list(value):
    return value if isinstance(value, list) else []


def prepare_source_context(parent):
    if not hasattr(parent, "source_context"):
        parent.source_context = DocumentContext(parent.chunks, parent.documents_by_id,
            parent.chunk_documents, parent.media, layout=layout_heading_lines(parent.root, parent.documents_by_id))
        parent.heading_index = er.LexicalIndex({cid: parent.source_context.search_text(cid) for cid in parent.chunk_documents})
        parent.title_index = er.LexicalIndex({cid: parent.documents_by_id[n]["title"] for cid, n in parent.chunk_documents.items()})


def no_evidence_response(retrieval):
    if retrieval.get("evidence"):
        return None
    if retrieval.get('clarification'):
        return retrieval['clarification']['question']
    temporal = retrieval.get("context_audit", {}).get("temporal", {})
    return ("Welke peildatum bedoel je? Zonder eenduidige datum kan ik niet bepalen welke bronnen toen beschikbaar waren."
            if temporal.get("needs_clarification") else
            "Ik vond geen passende bronpassages binnen de geselecteerde publicaties, tijdsafbakening en het bronbudget. Verduidelijk de vraag of pas de selectie aan.")


class ContextualRetriever(er.EvidenceRetriever):
    def initialize(self, parent, request):
        self.__dict__ = dict(parent.__dict__)
        self.context_request = request
        self.started = time.monotonic()
        self.mode = request.context_strategy
        self.query_policy = getattr(request, "query_policy", "current")
        self.temporal_instruction = temporal_instruction
        time_options = dict(cutoff=getattr(request, "temporal_cutoff", None),
                            request_date=getattr(request, "request_date", None))
        if getattr(request, 'temporal_policy', 'current') == 'research':
            from backend.pipeline.research_temporal import interpret_time as research_time, temporal_instruction as research_instruction
            self.intent = research_time(request.query, history=request.conversation_history or [], **time_options)
            self.temporal_instruction = research_instruction
        else:
            self.intent = interpret_time(request.query, **time_options)
        prepare_source_context(parent)
        self.source_context, self.heading_index, self.title_index = parent.source_context, parent.heading_index, parent.title_index
        self.rag = copy.copy(parent.rag)
        self.vector_strategy = getattr(request, "context_vector_strategy", "none")
        if self.vector_strategy != "none":
            raise ValueError("Losse contextvector-indexen zijn niet beschikbaar voor databasecollecties.")
        self.embedding_usage, self.embedding_cache = [], {}
        original_embedding = self.rag.embedding_func
        async def embed(texts):
            missing = list(dict.fromkeys(t for t in texts if t not in self.embedding_cache))
            if missing:
                began = time.monotonic()
                vectors = await original_embedding(missing)
                if len(vectors) != len(missing):
                    raise ValueError("Embeddingresultaat past niet bij de zoekvragen.")
                self.embedding_cache.update(zip(missing, vectors))
                self.embedding_usage.append({"stage": "embedding", "input_tokens_estimate": sum(len(self.rag.tokenizer.encode(t)) for t in missing),
                                             "text_count": len(missing), "seconds": time.monotonic()-began, "api_usage_available": False})
            return np.asarray([self.embedding_cache[t] for t in texts])
        self.rag.embedding_func = embed
        # Entity descriptions may aggregate sources published after a cutoff.
        # Literal source-scoped graph traversal remains valid; mixed vectors do not.
        if self.intent["mode"] == "as_of":
            self.rag.entities_vdb = None
        self.planner_instructions = er.PLANNER + PLANNING_ADDITION if self.query_policy != "current" else er.PLANNER
        self.selection_instructions = er.RERANKER + SELECTION_ADDITION
        self.skip_planner = self.query_policy == "original_fast" and not request.conversation_history and len(request.query.split()) <= 18 and not re.search(r"\b(?:die|dat|deze|dit|they|them|those|that|it|vergelijk|compare|versus)\b", request.query, re.I)
        self.repairs = {"rounds": 0, "queries": [], "structural": [], "stop_reason": "not_needed"}
        self.exposures = []
        self.alias_audit = []

    def scope(self, document_ids=None):
        text, media = super().scope(document_ids)
        allowed_docs = {n for n in self.documents_by_id if available_by(self.source_context.publications[n], self.intent)}
        return ({cid for cid in text if self.chunk_documents[cid] in allowed_docs},
                {mid for mid in media if self.docs[self.media[mid]["pdf_url"]][0] in allowed_docs})

    def context_plan(self, request, plan):
        plan["temporal"] = self.intent
        plan["context_version"] = self.source_context.version
        plan["query_policy"] = self.query_policy
        plan["planner_bypassed"] = self.skip_planner
        if self.query_policy != "current":
            proposed = plan.get("queries", [])
            proposed = [q for q in proposed if q not in {request.query, plan["resolved_query"]}]
            plan["queries"], audit = bounded_queries(request.query, plan["resolved_query"], proposed)
            plan.update(audit)
        else:
            plan["constraints"] = intent_constraints(request.query)
        return plan

    async def graph_sources(self, queries, text_scores, document_ids=None, entity_resolution_strategy="none", traversal="paths", max_hops=3):
        return await super().graph_sources(queries, text_scores, document_ids,
            "none" if self.intent["mode"] == "as_of" else entity_resolution_strategy, traversal, max_hops)

    async def search(self, queries, document_ids=None, diagnostics=None):
        if getattr(self.context_request, "query_fusion", "current") == "family":
            # Normalize each expansion family to one total vote; the original
            # question cannot be overwhelmed by many near-identical expansions.
            if any(self.scope(document_ids)):
                await self.rag.embedding_func(queries)
            rows = []
            for query in queries:
                rows.append(await super().search([query], document_ids, diagnostics))
            scores = [{}, {}]
            for i, pair in enumerate(rows):
                weight = 1 if i == 0 else 1 / max(1, len(rows)-1)
                for channel, values in enumerate(pair):
                    for cid, score in values.items():
                        scores[channel][cid] = scores[channel].get(cid, 0) + weight*score
            text, media = scores
        else:
            text, media = await super().search(queries, document_ids, diagnostics)
        if getattr(self.context_request, "query_aliases", False):
            allowed, _ = self.scope(document_ids)
            aliases, ambiguous = verified_aliases(self.context_request.query, self.source_context.aliases, allowed)
            self.alias_audit = {"used": aliases, "ambiguous_not_expanded": ambiguous}
            for alias in aliases:
                for cid, score in er.fusion([self.lexical.search(alias["expansion"], limit=20, allowed_ids=allowed)]).items():
                    text[cid] = text.get(cid, 0) + .3 * score / max(1, len(aliases))
        if getattr(self.context_request, "context_lexical", True) and (self.mode != "metadata" or getattr(self.context_request, "context_lexical_in_metadata", False)):
            allowed, _ = self.scope(document_ids)
            # Metadata is a bounded supplemental lane; exact body matches retain
            # their existing scores and source filtering occurs before ranking.
            for query in queries:
                for index, weight in ((self.heading_index, .35), (self.title_index, .12)):
                    for cid, score in er.fusion([index.search(query, limit=20, allowed_ids=allowed)]).items():
                        text[cid] = text.get(cid, 0) + score*weight/max(1, len(queries))
        return text, media

    def previews(self, text_ids, media_ids, queries):
        value = super().previews(text_ids, media_ids, queries)
        for item in value["text"]:
            item["source_context"] = self.source_context.compact(item["id"], provenance=False)
        for item in value["media"]:
            number = self.docs[self.media[item["id"]]["pdf_url"]][0]
            pub = self.source_context.publications[number]
            item["source_context"] = {"published": pub["value"] if pub else "unknown", "document": number}
        self.exposures.append({"text_ids": list(text_ids), "media_ids": list(media_ids),
                              "preview_tokens_estimate": len(self.rag.tokenizer.encode(json.dumps(value, ensure_ascii=False)))})
        return value

    def _structural(self, selection, allowed_text, allowed_media):
        selected_text = [cid for cid in _list(selection.get("text_ids")) if cid in allowed_text]
        selected_media = [mid for mid in _list(selection.get("media_ids")) if mid in allowed_media]
        for cid in list(selected_text):
            content = self.chunks[cid]["content"]
            ambiguous_start = bool(re.search(r"^(?:\s*\[[^\]]+\]\s*)?(?:deze groep|die groep|dit betekent|deze bevinding|this group|these findings|this means)\b", content, re.I))
            dependency = self.source_context.dependencies(cid, allowed_text, allowed_media, antecedent=ambiguous_start)
            self.repairs["structural"].append({"source": cid, **dependency})
            selected_text.extend(dependency["text_ids"])
            selected_media.extend(dependency["media_ids"])
        return {**selection, "text_ids": list(dict.fromkeys(selected_text)), "media_ids": list(dict.fromkeys(selected_media))}

    def _coverage(self, selection, candidates):
        rows = []
        for row in _list(selection.get("coverage"))[:8]:
            if not isinstance(row, dict) or not isinstance(row.get("aspect"), str):
                continue
            ids = [cid for cid in _list(row.get("evidence_ids")) if isinstance(cid, str) and cid in candidates]
            status = row.get("status")
            if status not in {"covered", "partial", "ambiguous", "conflicting", "not_found", "not_available_in_scope"}:
                status = "partial"
            if status == "covered" and not ids:
                status = "partial"
            rows.append({"aspect": row["aspect"][:300], "status": status, "evidence_ids": ids})
        if not rows:
            rows = [{"aspect": x[:300], "status": "not_found", "evidence_ids": []}
                    for x in _list(selection.get("missing"))[:5] if isinstance(x, str)]
        return rows

    async def repair_selection(self, request, selection, candidates, media_candidates, plan, call_usage, query_searches, notify):
        allowed_text, allowed_media = self.scope(request.document_ids)
        queries = plan["queries"]
        selection["coverage"] = self._coverage(selection, set(candidates+media_candidates))
        if self.mode in {"structured", "adaptive"}:
            selection = self._structural(selection, allowed_text, allowed_media)
            candidates = list(dict.fromkeys(candidates + selection["text_ids"]))
            media_candidates = list(dict.fromkeys(media_candidates + selection["media_ids"]))
        gaps = [r for r in selection["coverage"] if r["status"] in {"partial", "ambiguous", "conflicting", "not_found"}]
        if self.mode != "adaptive" or not gaps:
            self.repairs["stop_reason"] = "disabled" if self.mode != "adaptive" else "no_material_gap"
            return selection, candidates, media_candidates, queries
        proposed = [q.strip()[:500] for q in _list(selection.get("followup_queries")) if isinstance(q, str) and q.strip()]
        proposed = [q for q in proposed if er.normalize(q) not in {er.normalize(x) for x in queries}][:getattr(request, "followup_max_queries", 2)]
        spent = sum((c.get("api_usage") or {}).get("total_tokens", c.get("input_tokens_estimate", 0)+c.get("output_tokens_estimate", 0)) for c in call_usage)
        # Reserve two source-reading calls (answer and review) plus output/history.
        reserve = 2*request.evidence_budget + 2*len(self.rag.tokenizer.encode(request.query + json.dumps(request.conversation_history or []))) + 16384
        if spent + reserve + 12000 > getattr(request, "request_token_limit", 120000):
            self.repairs["stop_reason"] = "request_budget_reserved_for_answer_review"
            return selection, candidates, media_candidates, queries
        if (time.monotonic()-self.started)*1000 > getattr(request, "retrieval_deadline_ms", 60000):
            self.repairs["stop_reason"] = "deadline"
            return selection, candidates, media_candidates, queries
        if not proposed:
            self.repairs["stop_reason"] = "no_distinct_targeted_query"
            return selection, candidates, media_candidates, queries
        # This repair contract only revisits genuinely new candidate IDs. If
        # every eligible ID was already exposed, another search cannot supply
        # one. A future preview-refresh policy must revisit this stop condition.
        if allowed_text <= set(candidates) and allowed_media <= set(media_candidates):
            self.repairs.update(stop_reason='candidate_pool_exhausted', skipped_queries=proposed,
                eligible_text_count=len(allowed_text), eligible_media_count=len(allowed_media))
            return selection, candidates, media_candidates, queries
        await notify("searching", "Ontbrekende onderbouwing gericht opzoeken")
        extra_text, extra_media = await self.search(proposed, request.document_ids, diagnostics=query_searches)
        new_text = [cid for cid in er.ordered(extra_text)[:16] if cid not in candidates]
        new_media = [mid for mid in er.ordered(extra_media)[:6] if mid not in media_candidates]
        self.repairs.update(rounds=1, queries=proposed, added_candidates=new_text+new_media)
        if not new_text and not new_media:
            self.repairs["stop_reason"] = "no_new_candidates"
            return selection, candidates, media_candidates, list(dict.fromkeys(queries+proposed))
        await notify("selecting", "Aanvullende bronnen bij ontbrekende onderbouwing beoordelen")
        # Review new candidates beside selected evidence only, not the entire
        # original pool. Existing coverage is preserved unless explicitly replaced.
        text_pool = list(dict.fromkeys(selection["text_ids"] + new_text))
        media_pool = list(dict.fromkeys(selection["media_ids"] + new_media))
        follow = await er.json_call(self.rag, self.selection_instructions,
            {"question": request.query, "plan": plan, "remaining_needs": gaps,
             **self.previews(text_pool, media_pool, queries+proposed)})
        if not isinstance(follow, dict):
            raise ValueError("Aanvullende bronselectie is geen object.")
        if usage := follow.pop("_call_usage", None):
            call_usage.append({"stage": "selecting_followup", **usage})
        # Give newly selected evidence room while retaining previously supported
        # aspects. The post-admission audit reports any capacity loss explicitly.
        first = copy.deepcopy(selection)
        for key, pool in (("text_ids", text_pool), ("media_ids", media_pool)):
            additions = [cid for cid in _list(follow.get(key)) if isinstance(cid, str) and cid in pool and cid not in first[key]]
            selection[key] = list(dict.fromkeys(additions + first[key]))
        selection["coverage"] = self._coverage(follow, set(text_pool+media_pool)) or first["coverage"]
        selection["first_pass"] = first
        selection["missing"] = follow.get("missing", first.get("missing", []))
        selection = self._structural(selection, allowed_text, allowed_media)
        self.repairs["stop_reason"] = "round_limit"
        return (selection, list(dict.fromkeys(candidates + new_text + selection["text_ids"])),
                list(dict.fromkeys(media_candidates + new_media + selection["media_ids"])), list(dict.fromkeys(queries+proposed)))

    def pack(self, result, request):
        """Count exact serialized context and preserve dependency bundles."""
        if result.get('clarification'):
            result['plan'].update(query_policy=self.query_policy, temporal=self.intent,
                                  context_version=self.source_context.version)
            result['context_audit'] = {'implementation': VERSION, 'metadata_version': self.source_context.version,
                'strategy': self.mode, 'temporal': self.intent, 'vector_strategy': self.vector_strategy,
                'vector_version': None,
                'embedding_calls': [], 'repair': self.repairs, 'elapsed_seconds': time.monotonic()-self.started}
            return result
        allowed_text, allowed_media = self.scope(request.document_ids)
        # Repack the actual admitted sources with metadata and original bodies.
        # Dependencies omitted by the old parent cap are restored as a bundle.
        groups = []
        original_ids = [r["evidence_id"] for r in result["evidence"]]
        by_parent = {}
        for ref in result["evidence"]:
            by_parent.setdefault(ref.get("parent_chunk_id", ref["evidence_id"]), []).append(ref)
        # Merge overlapping dependency sets before deciding admission. Marking a
        # dependency handled before its bundle fits could otherwise drop it from
        # every later bundle while leaving an unsupported root in the context.
        bundles = []
        for root in by_parent:
            bundle, pending = set(), [root]
            while pending:
                cid = pending.pop()
                if cid in bundle:
                    continue
                bundle.add(cid)
                if cid in allowed_text and self.mode in {"structured", "adaptive"}:
                    deps = self.source_context.dependencies(cid, allowed_text, allowed_media,
                        antecedent=bool(re.search(r"^(?:\s*\[[^\]]+\]\s*)?(?:deze groep|die groep|this group|these findings)\b", self.chunks[cid]["content"], re.I)))
                    pending.extend(t for t in deps["text_ids"]+deps["media_ids"] if t not in bundle)
                if cid in allowed_media:
                    nearby = by_parent[cid][0].get("context_chunk_ids", []) if cid in by_parent else self.surrounding_chunks(cid, allowed_text, result["queries"])
                    pending.extend(t for t in nearby if t in allowed_text and t not in bundle)
            overlapping = [i for i, prior in enumerate(bundles) if prior & bundle]
            if overlapping:
                position = overlapping[0]
                for i in reversed(overlapping):
                    bundle.update(bundles.pop(i))
                bundles.insert(position, bundle)
            else:
                bundles.append(bundle)
        for bundle in bundles:
            rows = []
            for cid in sorted(bundle):
                if cid in allowed_text:
                    units = (self.passages.split_chunk(cid, preserve_tables=True)
                             if getattr(request, 'table_passage_policy', 'current') == 'compact'
                             else self.passages.split_chunk(cid))
                    if not units:
                        number = self.chunk_documents[cid]
                        doc = self.documents_by_id[number]
                        units = [{"evidence_id": cid, "parent_chunk_id": cid, "document": number,
                                  "title": doc["title"], "file_path": doc["pdf_url"],
                                  "pages": sorted(self.chunk_pages.get(cid, set())), "text": self.chunks[cid]["content"]}]
                    for unit in units:
                        rows.append({**unit, "kind": "text", "source_context": self.source_context.compact(cid, unit.get("start", 0))})
                elif cid in allowed_media:
                    media = self.media[cid]
                    number, doc = self.docs[media["pdf_url"]]
                    rows.append({"evidence_id": cid, "document": number, "title": doc["title"], "file_path": doc["pdf_url"], "kind": "media",
                        "pages": [f["pdf_page"] for f in media["fragments"]], "labels": media.get("display_labels", media.get("labels", [])),
                        "context_chunk_ids": by_parent[cid][0].get("context_chunk_ids", []) if cid in by_parent else self.surrounding_chunks(cid, allowed_text, result["queries"]),
                        "text": json.dumps({"bronnotitie": media.get("source_note"), "fragments": [{"pdf_page": f["pdf_page"], "item": f["item"]} for f in media["fragments"]]}, ensure_ascii=False),
                        "source_context": {"document": number, "published": (self.source_context.publications[number] or {}).get("value", "unknown")}})
            groups.append((bundle, rows))

        def render(rows):
            contexts, blocks, refs = {}, [], []
            for row in rows:
                metadata = row["source_context"]
                # Provenance IDs remain on API references and in the sidecar;
                # the model needs the compact literal context, not repeated IDs.
                serialized = json.dumps({k: v for k, v in metadata.items() if k != "section_sources"}, sort_keys=True, ensure_ascii=False)
                if serialized not in contexts:
                    contexts[serialized] = "C" + str(len(contexts)+1)
                ref = {**row, "reference_id": str(len(refs)+1), "context_id": contexts[serialized]}
                refs.append(ref)
                blocks.append(f"\nBEWIJS [{ref['reference_id']}] {ref['title']} | PDF-pagina's {ref['pages']} | context {ref['context_id']}\n{ref['text']}\n")
            registry = {v: json.loads(k) for k, v in contexts.items()}
            prefix = self.temporal_instruction(self.intent) + "BRONCONTEXT (catalogus en oorspronkelijke koppen; geen extra bevindingen):\n" + json.dumps(registry, ensure_ascii=False) + "\n"
            return prefix + "\n".join(blocks), refs

        accepted, omitted = [], []
        for bundle, rows in groups:
            trial, _ = render(accepted + rows)
            if len(self.rag.tokenizer.encode(trial)) <= request.evidence_budget:
                accepted.extend(rows)
            else:
                omitted.append({"source_ids": sorted(bundle), "reason": "budget", "required_serialized_tokens": len(self.rag.tokenizer.encode(trial))})
        context, refs = render(accepted)
        if not refs:
            context += "\nGeen relevante bronpassages binnen de selectie, tijdsafbakening en het budget. Geef alleen deze beperking; gok geen inhoudelijk antwoord."
        result.update(context=context, evidence=refs, tokens=len(self.rag.tokenizer.encode(context)))
        admitted = {r["parent_chunk_id"] for r in refs if r.get("parent_chunk_id")}
        result["admitted_parent_chunk_ids"] = sorted(admitted)
        result["graph"]["supported_paths"] = [p for p in result["graph"].get("supported_paths", []) if all(set(ids) & admitted for ids in p["edge_source_ids"])]
        result["graph"]["admitted_graph_sources"] = sorted(set(result["graph"].get("admitted_graph_sources", [])) & admitted)
        present = admitted | {r["evidence_id"] for r in refs}
        coverage = self._coverage(result.get("selection", {}), allowed_text | allowed_media)
        for row in coverage:
            if row["status"] == "covered" and not set(row["evidence_ids"]) <= present:
                row["status"] = "excluded_by_budget"
        # Related suggestions contain old numeric citation IDs after repacking.
        # Relink by stable evidence ID and remove missing sources.
        by_id = {r["evidence_id"]: r for r in refs}
        for item in result.get("exploration", {}).get("related", []):
            item["sources"] = [{**r, "reference_id": by_id[r["evidence_id"]]["reference_id"]} for r in item["sources"] if r["evidence_id"] in by_id]
        result["context_audit"] = {"implementation": VERSION, "metadata_version": self.source_context.version,
            "vector_strategy": self.vector_strategy, "vector_version": None,
            "aliases": self.alias_audit,
            "strategy": self.mode, "temporal": self.intent, "repair": self.repairs, "coverage": coverage,
            "exposures": self.exposures, "omitted_bundles": omitted, "initial_admitted_ids": original_ids,
            "final_admitted_ids": [r["evidence_id"] for r in refs], "embedding_calls": self.embedding_usage,
            "elapsed_seconds": time.monotonic()-self.started}
        return result


async def retrieve_contextual(parent, request, base=None, progress=None):
    retriever = object.__new__(ContextualRetriever)
    retriever.initialize(parent, request)
    if base:
        audit = base.get("context_audit", {})
        if audit.get("metadata_version") != retriever.source_context.version or audit.get("strategy") != request.context_strategy or audit.get("temporal") != retriever.intent or audit.get("vector_strategy", "none") != retriever.vector_strategy or audit.get("vector_version") != None:
            raise ValueError("Bewaarde context hoort bij andere metadata of tijdsafbakening.")
        # Changed query policy/fusion and repairs must never reuse a previous plan.
        if base.get("plan", {}).get("query_policy") != retriever.query_policy:
            raise ValueError("Bewaarde context hoort bij een andere vraagstrategie.")
    local = copy.copy(request)
    if retriever.intent["mode"] == "as_of":
        local.conversation_history = [m for m in request.conversation_history or [] if m.get("role") == "user"]
    history_audit = None
    if getattr(request, "history_policy", "current") == "bounded":
        local.conversation_history, history_audit = select_relevant_history(local.conversation_history,
            request.query, retriever.rag.tokenizer, getattr(request, "history_token_budget", 3000))
    result = await er.EvidenceRetriever.retrieve(retriever, local, base, progress)
    result = retriever.pack(result, local)
    result["effective_history"] = local.conversation_history or []
    if history_audit:
        result["context_audit"]["history"] = history_audit
    return result

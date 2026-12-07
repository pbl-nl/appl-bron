"""Shared query preparation, generation and review over a collection snapshot."""
from __future__ import annotations

import hashlib
import json
import time
import copy
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

from fastapi import HTTPException
from pydantic import Field, StrictInt, model_validator
from backend.upstream_request import QueryRequest

from backend.pipeline.path_context import PathSettings
from backend.pipeline.generation_messages import answer_messages
from backend.pipeline.source_coverage import source_coverage
from backend.pipeline.evidence_retrieval import ANSWER_INSTRUCTIONS
from backend.pipeline.evidence_sources import link_citations, citation_ids
from backend.pipeline.dutch_output import ensure_dutch, dutch_stream
from backend.pipeline.conversation_context import context_info, prepare_history, estimate_usage, RequestUsage, OUTPUT_RESERVE, SAFETY_RESERVE
from backend.pipeline.request_limits import new_ledger, limited_rag
from backend.pipeline.answer_review import review_answer, _evidence_texts
from backend.pipeline.source_calculations import prepare_calculation, calculation_instruction, requested_calculation, displayed_calculations
from backend.pipeline.request_cost import request_cost
from backend.pipeline.research_intent import ClarificationUsage

DEFAULTS_PATH = Path(__file__).resolve().parents[2] / "config/pilot-defaults.json"
PILOT_DEFAULTS = json.loads(DEFAULTS_PATH.read_text(encoding="utf-8")) if DEFAULTS_PATH.exists() else {}


class PilotRequest(QueryRequest):
    use_paths: bool = False
    path_settings: PathSettings = PathSettings()
    media_method: Literal["none", "layout", "structured", "verified"] = "none"
    media_budget: int = 6000
    reasoning_effort: Literal["low", "medium"] = "low"
    metadata_route: Literal["off", "verified-v1"] = "off"
    base_case_id: UUID | None = None
    retrieval_strategy: Literal["legacy", "fused", "decomposed", "graph", "reranked", "iterative"] = "legacy"
    evidence_budget: int = 24000
    planning_strategy: Literal["current", "original", "complementary", "standard"] = "current"
    intent_policy: Literal['current', 'clarify'] = 'current'
    table_passage_policy: Literal['current', 'compact'] = 'current'
    method_reservation_policy: Literal['current', 'selected-documents-v1'] = 'current'
    temporal_policy: Literal['current', 'research'] = 'current'
    entity_resolution_strategy: Literal["none", "casefold", "curated"] = "none"
    graph_traversal: Literal["paths", "neighbors", "source_seeded"] = "paths"
    graph_max_hops: int = Field(default=3, ge=1, le=4)
    document_ids: list[StrictInt] | None = None
    context_strategy: Literal["none", "metadata", "structured", "adaptive"] = "none"
    query_policy: Literal["current", "bounded", "original_fast"] = "current"
    query_fusion: Literal["current", "family"] = "current"
    context_lexical: bool = True
    context_vector_strategy: Literal["none", "contextual", "hybrid"] = "none"
    history_policy: Literal["current", "bounded"] = "current"
    history_token_budget: int = Field(default=3000, ge=512, le=8000)
    query_aliases: bool = False
    temporal_cutoff: str | None = None
    request_date: str | None = None
    followup_max_queries: int = Field(default=2, ge=0, le=2)
    request_token_limit: int = Field(default=120000, ge=32000, le=1000000)
    retrieval_deadline_ms: int = Field(default=60000, ge=1000, le=180000)

    @model_validator(mode="after")
    def validate_temporal_context(self):
        from backend.pipeline.temporal_context import interpret_time
        if self.intent_policy == 'clarify' and self.retrieval_strategy in {'legacy', 'fused'}:
            raise ValueError('Vraagverduidelijking vereist een zoekroute met planning.')
        if self.retrieval_strategy == 'legacy' and (self.table_passage_policy != 'current'
                or self.method_reservation_policy != 'current' or self.temporal_policy != 'current'):
            raise ValueError('Experimentele verbeteringen vereisen de actuele bronzoekroute.')
        if self.temporal_policy != 'current' and self.context_strategy == 'none':
            raise ValueError('Uitgebreide tijdsinterpretatie vereist broncontext.')
        if self.temporal_cutoff and self.context_strategy == "none":
            raise ValueError("Een historische peildatum vereist contextgestuurd zoeken.")
        if self.context_vector_strategy != "none" and self.context_strategy == "none":
            raise ValueError("Een contextvectorindex vereist contextgestuurd zoeken.")
        if self.context_strategy != "none":
            interpret_time(self.query, cutoff=self.temporal_cutoff, request_date=self.request_date)
            if self.retrieval_strategy == "legacy":
                raise ValueError("Contextgestuurd zoeken vereist de actuele bronzoekroute.")
        return self

    @model_validator(mode="before")
    @classmethod
    def apply_defaults(cls, value):
        return {**PILOT_DEFAULTS, **value} if isinstance(value, dict) else value







class PilotQueries:

    def refresh_publications(self):
        self.catalog.refresh()
        self.publications = [p for p in self.catalog.publications() if p.get("queryable", False)]
        self.publication_ids = {p["document_id"] for p in self.publications}

    def validate_scope(self, request):
        self.refresh_publications()
        if request.document_ids is not None:
            if not set(request.document_ids) <= self.publication_ids:
                raise HTTPException(422, "De bronselectie bevat een onbekende publicatie.")
            request.document_ids = sorted(set(request.document_ids))
        if not 4000 <= request.evidence_budget <= 40000:
            raise HTTPException(422, "Het bronbudget moet tussen 4000 en 40000 tokens liggen.")

    def conversation(self, request, corpus_version):
        self.validate_scope(request)
        capacity = context_info(self.rag.llm_model_name)["context_window_tokens"]
        budget = max(0, capacity - OUTPUT_RESERVE - SAFETY_RESERVE - request.evidence_budget
                     - len(self.rag.tokenizer.encode(request.query))) if capacity else 48000
        try:
            history, info = prepare_history(request.conversation_history, request.document_ids,
                self.publication_ids, self.rag.tokenizer, budget, corpus_version, known_ids=self.catalog.by_id)
        except (ValueError, TypeError) as exc:
            raise HTTPException(422, "Ongeldige gespreksgeschiedenis: " + str(exc)) from exc
        estimate = estimate_usage(self.rag.tokenizer, self.rag.llm_model_name, request.query, history,
            ANSWER_INSTRUCTIONS, history_info=info, evidence_budget=request.evidence_budget)
        if capacity and estimate["input_tokens"] + request.evidence_budget + OUTPUT_RESERVE > capacity:
            raise HTTPException(422, "Deze vraag past niet in het contextvenster. Verkort de vraag.")
        return history, estimate

    def metadata(self, case, arm):
        return {"document_ids": case.get("document_ids"), "corpus_version": case.get("corpus_version", case["graph_sha256"]),
                **({'clarification': case['retrieval']['clarification']} if case.get('retrieval', {}).get('clarification') else {}),
                "retrieval_plan": case.get("retrieval", {}).get("plan", {}),
                "exploration": case.get("retrieval", {}).get("exploration", {}),
                "context_audit": case.get("retrieval", {}).get("context_audit", {}),
                "calculations": case.get("displayed_calculations", []),
                "context_usage": case.get("context_usage_by_arm", {}).get(arm, case.get("context_usage", {}))}

    def coverage(self, case, arm):
        return source_coverage(case['query'], case['references'][arm], self.publications)


    async def prepare_evidence(self, request, started, graph_hash, history_usage, progress=None):
        original_request = request.model_dump(mode="json")
        if not 4000 <= request.evidence_budget <= 40000:
            raise HTTPException(422, "Het bronbudget moet tussen 4000 en 40000 tokens liggen.")
        base = None
        ledger = new_ledger(request.request_token_limit)
        request_rag = limited_rag(self.rag, ledger)
        if request.context_strategy != "none":
            from backend.pipeline.contextual_retrieval import prepare_source_context
            prepare_source_context(self.evidence_retriever)
        retriever = copy.copy(self.evidence_retriever)
        retriever.rag = request_rag
        result = None
        if request.metadata_route == 'verified-v1':
            metadata_hook = getattr(self, 'prepare_metadata_evidence', None)
            if metadata_hook is not None:
                result = await metadata_hook(request)
        if result is None:
            result = await retriever.retrieve(request, base, progress=progress)
        if "effective_history" in result:
            request = request.model_copy(update={"conversation_history": result["effective_history"]})
        clarification = result.get('clarification')
        from backend.pipeline.research_intent import conditional_answer_context, conditional_answer_instruction
        intent_answer_context = conditional_answer_context({'request': original_request,
            'retrieval': result, 'history': request.conversation_history or []})
        intent_instruction = conditional_answer_instruction(intent_answer_context)
        if progress and not clarification and requested_calculation(request.query):
            await progress("calculating", "Gevraagde berekening aan oorspronkelijke bronwaarden toetsen")
        reference_groups = {str(r["reference_id"]): r.get("parent_chunk_id", r["evidence_id"]) for r in result["evidence"]}
        calculation_audit = ({'calculations': [], 'attempts': [], 'status': 'clarification_needed'} if clarification else
            await prepare_calculation(request_rag, request.query,
                _evidence_texts(result["context"], result["evidence"]), reference_groups))
        calculations = calculation_audit["calculations"]
        for attempt in calculation_audit.get("attempts", []):
            if attempt.get("usage"):
                result.setdefault("call_usage", []).append({"stage": "calculating", **attempt["usage"]})
        instructions = ANSWER_INSTRUCTIONS + calculation_instruction(calculations) + intent_instruction
        prompt = ANSWER_INSTRUCTIONS + "\n\n" + result["context"] + calculation_instruction(calculations) + intent_instruction
        generation_query = request.query
        preferences = []
        if request.response_type and request.response_type not in {"Multiple Paragraphs", PILOT_DEFAULTS.get("response_type")}:
            preferences.append("Gewenste antwoordvorm: " + request.response_type)
        if request.user_prompt and request.user_prompt != PILOT_DEFAULTS.get("user_prompt"):
            preferences.append(request.user_prompt)
        if preferences:
            generation_query += "\n\nAanvullende antwoordvoorkeuren (binnen de regels voor brongebruik):\n" + "\n".join(preferences)
        references = result["evidence"]
        graph = result["graph"]
        pathrag = {"version": "source-led-graph-1", "paths": graph.get("supported_paths", []),
                   "added_chunks": graph.get("admitted_graph_sources", []), "seeds": graph.get("seeds", [])}
        media = {"method": "structured", "images": [], "objects": [
            {"id": r["evidence_id"], "title": r["title"], "labels": r["labels"], "pages": r["pages"],
             "pdf_url": r["file_path"]} for r in references if r["kind"] == "media"]}
        usage = estimate_usage(self.rag.tokenizer, self.rag.llm_model_name, generation_query,
            request.conversation_history or [], instructions, result["context"], history_usage,
            evidence_budget=request.evidence_budget)
        usage["source_context_pending"] = False
        if clarification:
            usage = ClarificationUsage().apply(usage, self.rag.tokenizer, clarification['question'])
        case = {"case_id": str(uuid4()), "query": request.query, "request": original_request,
                "request_ledger": ledger,
                "preparation_version": 4, "document_ids": request.document_ids,
                "calculations": calculations, "calculation_audit": calculation_audit,
                "corpus_version": getattr(self, "corpus_version", graph_hash), "generation_query": generation_query,
                "context_usage": usage,
                "model": self.rag.llm_model_name, "reasoning_effort": request.reasoning_effort,
                "temperature": None, "answer_cache": False, "graph_sha256": graph_hash,
                "preparation_seconds": round(time.monotonic()-started, 3), "retrieval": result,
                "pathrag": pathrag, "baseline_context": result["context"], "added_context": "",
                "baseline_data": {"data": {"entities": [], "relationships": [], "references": references,
                    "chunks": [{"chunk_id": r.get("parent_chunk_id", r["evidence_id"]), "reference_id": r["reference_id"],
                                "content": getattr(self, "chunks", {}).get(r.get("parent_chunk_id", r["evidence_id"]), {}).get("content", r.get("text", ""))}
                               for r in references if r["kind"] == "text"]}},
                "media": media, "media_by_arm": {a: media for a in ["baseline", "paths"]},
                "media_context": {a: "" for a in ["baseline", "paths"]},
                "prompts": {a: prompt for a in ["baseline", "paths"]}, "history": request.conversation_history or [],
                "references": {a: references for a in ["baseline", "paths"]},
                "prompt_tokens": {a: usage["input_tokens"] for a in ["baseline", "paths"]},
                "prompt_sha256": {a: hashlib.sha256(prompt.encode()).hexdigest() for a in ["baseline", "paths"]}}
        if intent_answer_context:
            case['intent_answer_context'] = intent_answer_context
        (self.audit_dir / f"{case['case_id']}.json").write_text(json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8")
        return case



    async def answer(self, case, arm, stream=False):
        if case["model"] != self.rag.llm_model_name:
            raise HTTPException(409, "Deze vraag hoort bij een ander model. Bereid de vergelijking opnieuw voor.")
        clarification = case.get('retrieval', {}).get('clarification')
        if clarification or (case.get("request", {}).get("context_strategy", "none") != "none" and not case.get("retrieval", {}).get("evidence")):
            from backend.pipeline.contextual_retrieval import no_evidence_response
            message = no_evidence_response(case["retrieval"])
            case["deterministic_no_evidence_response"] = True
            # Streaming progress and final persistence still need a tracker when
            # no generation call is made. Any planner cost stays in the ledger.
            case["_usage"] = ClarificationUsage() if clarification else RequestUsage()
            if not stream:
                return message
            async def empty_source_stream():
                yield message
            return empty_source_stream()
        usage = case.get("context_usage_by_arm", {}).get(arm, case.get("context_usage"))
        if usage:
            case["context_usage"] = usage
            capacity = usage.get("context_window_tokens")
            if capacity and usage["input_tokens"] + OUTPUT_RESERVE > capacity:
                raise HTTPException(422, "De gevonden bronnen en het gesprek passen samen niet in het contextvenster. Verklein de bronselectie of start een nieuw gesprek.")
        # Explicit same parameters in both arms. The model binding makes a real
        # provider request; no cached answer is read or written here.
        tracker = RequestUsage()
        case["_usage"] = tracker
        options = {"reasoning_effort": case["reasoning_effort"], "token_tracker": tracker,
                   "max_completion_tokens": OUTPUT_RESERVE}
        if stream:
            options["stream_options"] = {"include_usage": True}
        try:
            options["messages"] = answer_messages(case, arm, self.root)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        request_rag = limited_rag(self.rag, case["request_ledger"]) if case.get("request_ledger") is not None else self.rag
        options["request_stage"] = "generation" if case.get("request_ledger") is not None else None
        if options["request_stage"] is None:
            options.pop("request_stage")
        result = await request_rag.llm_model_func(case.get("generation_query", case["query"]), system_prompt=case["prompts"][arm],
            history_messages=case["history"], stream=stream, enable_cot=False,
            scp_request_options=options)
        return await ensure_dutch(result, request_rag) if isinstance(result, str) else dutch_stream(result, request_rag)

    async def review(self, case, arm, draft):
        if case.get("deterministic_no_evidence_response"):
            case["answer_review"] = {"reviewed": False, "status": 'clarification_needed' if case.get('retrieval', {}).get('clarification') else "no_evidence", "review_call_count": 0,
                                     "reason": "Deterministic scope/clarification response; no factual answer generated"}
            case["generation_draft"] = draft
            return draft
        if not case.get("retrieval"):
            return draft
        request_rag = limited_rag(self.rag, case["request_ledger"]) if case.get("request_ledger") is not None else self.rag
        answer, metadata = await review_answer(request_rag, case, arm, draft)
        case["answer_review"] = metadata
        case["displayed_calculations"] = displayed_calculations(answer, case.get("calculations", [])) if metadata.get("reviewed") else []
        case["generation_draft"] = draft
        return answer

    def save_answer(self, case, arm, answer, seconds):
        run_id = str(uuid4())
        raw_answer = answer
        if case.get("retrieval"):
            answer = link_citations(answer, case["references"][arm])
        cited = citation_ids(raw_answer)
        used = [r for r in case["references"][arm] if str(r["reference_id"]) in cited]
        usage = case.get("_usage", RequestUsage()).apply(case.get("context_usage", {"input_tokens":case["prompt_tokens"][arm]}), self.rag.tokenizer, raw_answer)
        result = {"run_id": run_id, "case_id": case["case_id"], "arm": arm,
                  "raw_response": raw_answer,
                  "response": answer, "references": case["references"][arm],
                  "seconds": round(seconds, 3), "prompt_tokens": case["prompt_tokens"][arm],
                  "prompt_sha256": case["prompt_sha256"][arm], "answer_cache": False,
                  "media": case.get("media_by_arm", {}).get(arm, case.get("media", {})), "model": case["model"],
                  "source_coverage": self.coverage(case, arm),
                  **self.metadata(case, arm), "context_usage": usage,
                  "cited_reference_ids": [str(r["reference_id"]) for r in used],
                  "referenced_document_ids": sorted({r["document"] for r in used if r.get("document")}),
                  "paths_used": len(case["pathrag"]["paths"]) if arm == "paths" else 0}
        if case.get("answer_review"):
            result["answer_review"] = case["answer_review"]
            result["generation_draft"] = case["generation_draft"]
        result["request_usage"] = request_cost(case, usage, self.root)
        (self.audit_dir / f"answer-{run_id}.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        return result



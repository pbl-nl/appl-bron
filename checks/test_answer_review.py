"""Answer review contracts using one model stub and no provider/network calls."""
import hashlib
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.pipeline.answer_review import REVIEW_RESPONSE_FORMAT, arithmetic_violations, review_answer


class AnswerReviewTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.case = {"query": "Bereken het verschil in procentpunten.",
            "generation_query": "Bereken het verschil in procentpunten. Geef ook de populatie.",
            "retrieval": {"plan": {"resolved_query": "Vergelijk de gepubliceerde aandelen voor deze groepen."},
                "context": "BEWIJS [1] Rapport | PDF-pagina's [3]\nTabel: groep A 46%; groep B 8%. Het totaal is 100%.\n"
                           "BEWIJS [2] Methoden | PDF-pagina's [5]\nDe uitkomsten gaan over volwassenen in 2019-2024."},
            "references": {"paths": [
                {"reference_id": "1", "evidence_id": "table-1", "kind": "media", "title": "Tabel", "pages": [3]},
                {"reference_id": "2", "evidence_id": "passage-2", "kind": "text", "title": "Methoden", "pages": [5]}]}}
        self.rag = SimpleNamespace(llm_model_name="gpt-6-luna", tokenizer=SimpleNamespace(encode=lambda text: text.split()))

    def response(self, answer, corrections=None, raw=None):
        async def llm(*args, **kwargs):
            kwargs["scp_request_options"]["token_tracker"].add_usage(
                {"prompt_tokens": 800, "completion_tokens": 120, "total_tokens": 920})
            return raw if raw is not None else json.dumps({"answer": answer, "corrections": corrections or []}, ensure_ascii=False)
        self.rag.llm_model_func = AsyncMock(side_effect=llm)

    async def test_one_call_preserves_original_context_and_repairs_arithmetic(self):
        reviewed = "De bron vermeldt 46% voor groep A en 8% voor groep B. Ik bereken daaruit geen verschil. [1]"
        self.response(reviewed, ["De eigen berekening is vervangen door oorspronkelijke bronwaarden."])
        draft = "Het verschil is 38 procentpunt (46 − 8). [1]"
        answer, metadata = await review_answer(self.rag, self.case, "paths", draft)
        self.assertEqual(answer, reviewed)
        self.assertTrue(metadata["reviewed"])
        self.assertEqual(metadata["review_call_count"], 1)
        self.assertEqual(metadata["draft_hash"], hashlib.sha256(draft.encode()).hexdigest())
        self.assertEqual(metadata["reviewed_answer_hash"], hashlib.sha256(reviewed.encode()).hexdigest())
        self.assertEqual(metadata["usage"]["request_total_tokens"], 920)
        self.assertFalse(metadata["usage"]["estimated"])
        self.rag.llm_model_func.assert_awaited_once()
        args, kwargs = self.rag.llm_model_func.call_args
        payload = json.loads(args[0])
        self.assertEqual(payload["selected_original_context"], self.case["retrieval"]["context"])
        self.assertEqual(payload["draft_answer"], draft)
        self.assertEqual(payload["resolved_question"], self.case["retrieval"]["plan"]["resolved_query"])
        self.assertEqual(kwargs["scp_request_options"]["reasoning_effort"], "low")
        self.assertEqual(kwargs["scp_request_options"]["response_format"], REVIEW_RESPONSE_FORMAT)
        schema = REVIEW_RESPONSE_FORMAT["json_schema"]
        self.assertEqual(REVIEW_RESPONSE_FORMAT["type"], "json_schema")
        self.assertTrue(schema["strict"])
        self.assertFalse(schema["schema"]["additionalProperties"])
        self.assertEqual(set(schema["schema"]["required"]), {"answer", "corrections"})
        self.assertEqual(schema["schema"]["properties"], {
            "answer": {"type": "string"}, "corrections": {"type": "array", "items": {"type": "string"}}})
        self.assertEqual(json.loads(metadata["raw_review_response"])["answer"], reviewed)
        self.assertEqual(metadata["raw_review_response_hash"], hashlib.sha256(metadata["raw_review_response"].encode()).hexdigest())
        self.assertFalse(kwargs["stream"])

    async def test_azure_deployment_name_is_allowed_for_review(self):
        reviewed = "De bron vermeldt 46% voor groep A. [1]"
        self.rag.config = {"api_base": "https://example.openai.azure.com/openai/v1"}
        self.rag.llm_model_name = "bron-answer-prod"
        self.response(reviewed)

        answer, metadata = await review_answer(self.rag, self.case, "paths", "Concept [1]")

        self.assertEqual(answer, reviewed)
        self.assertTrue(metadata["reviewed"])
        self.assertEqual(metadata["model"], "bron-answer-prod")
        self.assertEqual(metadata["review_call_count"], 1)
        self.rag.llm_model_func.assert_awaited_once()

    async def test_non_azure_custom_model_stays_unsupported(self):
        self.rag.config = {"api_base": "https://api.openai.com/v1"}
        self.rag.llm_model_name = "custom-openai-model"
        self.response("De bron vermeldt 46% voor groep A. [1]")

        answer, metadata = await review_answer(self.rag, self.case, "paths", "Concept [1]")

        self.assertFalse(metadata["reviewed"])
        self.assertEqual(metadata["fallback_reason"], "unsupported_review_model")
        self.assertEqual(metadata["review_call_count"], 0)
        self.rag.llm_model_func.assert_not_awaited()

    async def test_remaining_arithmetic_fails_closed_without_numeric_result(self):
        for arithmetic in ("Het verschil is 38 procentpunt (46 − 8). [1]",
                           "We berekenen 46 - 8 = 38. [1]", "Dat is 46 minus 8. [1]"):
            self.response(arithmetic)
            answer, metadata = await review_answer(self.rag, self.case, "paths", arithmetic)
            self.assertFalse(metadata["reviewed"])
            self.assertEqual(metadata["fallback_reason"], "arithmetic_after_review")
            self.assertNotIn("38", answer)
            self.assertNotIn("46", answer)
            self.assertIn("[1]", answer)
            self.assertNotIn("[2]", answer)  # Original table link is preferred.
            self.rag.llm_model_func.assert_awaited_once()

    async def test_literal_source_interval_survives_review_and_keeps_raw_audit(self):
        self.case['retrieval']['context']='BEWIJS [1] Raming\nDe raming is 500 [480-520] megaton.'
        raw='De gepubliceerde raming is 500 megaton [480–520]. [1]'
        self.response(raw)
        answer,metadata=await review_answer(self.rag,self.case,'paths',raw)
        self.assertTrue(metadata['reviewed'])
        self.assertEqual(answer,'De gepubliceerde raming is 500 megaton (480–520). [1]')
        self.assertEqual(json.loads(metadata['raw_review_response'])['answer'],raw)
        self.assertEqual(len(metadata['source_interval_rendering']),1)

    async def test_explaining_invalid_ratio_survives_review(self):
        raw='8/25 is geen geldige teller-noemercombinatie: de twee aantallen gaan over verschillende populaties. [1]'
        self.response(raw)
        answer,metadata=await review_answer(self.rag,self.case,'paths',raw)
        self.assertTrue(metadata['reviewed'])
        self.assertEqual(answer,raw)

    async def test_unknown_or_missing_citations_fail_closed(self):
        for text, reason in (("De onderzochte groep bestaat uit volwassenen. [99]", "unknown_citation_ids"),
                             ("De onderzochte groep bestaat uit volwassenen.", "missing_citations")):
            self.response(text)
            answer, metadata = await review_answer(self.rag, self.case, "paths", "Concept [1]")
            self.assertEqual(metadata["fallback_reason"], reason)
            self.assertFalse(metadata["reviewed"])
            self.assertNotIn("[99]", answer)

    async def test_calculation_exception_is_request_local_and_guard_still_applies(self):
        from backend.pipeline.source_calculations import validate_calculation
        from checks.test_source_calculations import plan,EVIDENCE
        ledger=validate_calculation('Calculate the difference.',plan(),EVIDENCE)
        self.case['calculation_audit']={'plan':plan()}
        self.case['retrieval']['context']='BEWIJS [1] Original\n'+EVIDENCE['1']+'\nBEWIJS [2] Original\n'+EVIDENCE['2']
        self.case['calculations']=[ledger]
        self.response('Het berekende verschil is 75.832 gebruikers. [1]')
        await review_answer(self.rag,self.case,'paths','Concept [1]')
        options=self.rag.llm_model_func.call_args.kwargs['scp_request_options']
        self.assertEqual(json.loads(options['messages'][-1]['content'])['verified_calculations'],[ledger])
        self.assertIn('75',options['messages'][0]['content'])
        self.case.pop('calculations')
        await review_answer(self.rag,self.case,'paths','Concept [1]')
        options=self.rag.llm_model_func.call_args.kwargs['scp_request_options']
        self.assertNotIn('verified_calculations',json.loads(options['messages'][-1]['content']))
        self.assertNotIn('75832',options['messages'][0]['content'])

    async def test_live_percentage_difference_uses_only_revalidated_scoped_ledger(self):
        fixture=json.loads((Path(__file__).parent/'fixtures/verified-percentage-difference.json').read_text(encoding='utf8'))
        case=fixture['case'];answer=fixture['review_answer']
        self.response(answer)
        actual,meta=await review_answer(self.rag,case,'paths',answer)
        self.assertTrue(meta['reviewed']);self.assertEqual(actual,answer)
        payload=json.loads(self.rag.llm_model_func.call_args.kwargs['scp_request_options']['messages'][-1]['content'])
        self.assertEqual(payload['verified_calculations'][0]['unit'],'procentpunten')
        for bad in ['Het berekende verschil is 5 procentpunten. [1]',
                    'Het berekende verschil is −4 procentpunten. [1]',
                    'Het berekende verschil is 4 procentpunten. [2]',
                    'Het verschil is 4 procentpunten. [1]']:
            self.response(bad)
            _,meta=await review_answer(self.rag,case,'paths',bad)
            self.assertEqual(meta['fallback_reason'],'arithmetic_after_review')
        case['calculation_audit']['plan']['operands'][0]['literal']='999'
        self.response(answer)
        _,meta=await review_answer(self.rag,case,'paths',answer)
        self.assertEqual(meta['fallback_reason'],'arithmetic_after_review')

    async def test_compound_known_citations_are_valid_and_unknown_members_fail_closed(self):
        valid = "De cijfers gaan over volwassenen in de genoemde onderzoeksperiode. [1–2]"
        self.response(valid)
        answer, metadata = await review_answer(self.rag, self.case, "paths", valid)
        self.assertEqual(answer, valid)
        self.assertTrue(metadata["reviewed"])
        for citation in ("[1–3]", "[1, 2—4]", "[1] [2–3]"):
            self.response("De cijfers gaan over volwassenen in de onderzoeksperiode. " + citation)
            answer, metadata = await review_answer(self.rag, self.case, "paths", "Concept [1]")
            self.assertFalse(metadata["reviewed"])
            self.assertEqual(metadata["fallback_reason"], "unknown_citation_ids")
            self.assertIn("3", metadata["unknown_citation_ids"])
            self.assertNotIn(citation, answer)

    async def test_huge_or_reversed_ranges_fail_closed_even_beside_a_valid_citation(self):
        for citation in ("[1–99999999999999999999]", "[1–1001]", "[20–3]", "[1–]"):
            self.response("De onderzoeksperiode betreft volwassenen. [1] " + citation)
            _, metadata = await review_answer(self.rag, self.case, "paths", "Concept [1]")
            self.assertFalse(metadata["reviewed"])
            self.assertEqual(metadata["fallback_reason"], "invalid_citation_format")
            self.assertEqual(metadata["citation_format_errors"][0]["citation"], citation)

    async def test_source_year_intervals_are_not_unknown_citations(self):
        text = "Het onderzoek gaat over volwassenen in de periode [2019–2024]. [2]"
        self.response(text)
        answer, metadata = await review_answer(self.rag, self.case, "paths", text)
        self.assertEqual(answer, text)
        self.assertTrue(metadata["reviewed"])

    def test_spaced_citation_ranges_are_not_arithmetic_and_code_is_not_a_source(self):
        self.assertEqual(arithmetic_violations("De uitkomsten staan in de bronnen. [1 - 2]"), [])
        evidence = {"1": "Het gepubliceerde verschil is 3,5 procentpunten."}
        self.assertTrue(arithmetic_violations("De verandering is 3,5 procentpunten. `[1]`", evidence))

    async def test_malformed_json_and_api_failure_never_publish_draft(self):
        secret_draft = "Ongecontroleerde conclusie 123456. [1]"
        for raw in ("Dit is geen JSON", '{"answer":"Bron [1]","corrections":"geen"}',
                    '{"answer":"Bron [1]","corrections":[],"extra":"niet toegestaan"}'):
            self.response("", raw=raw)
            answer, metadata = await review_answer(self.rag, self.case, "paths", secret_draft)
            self.assertEqual(metadata["fallback_reason"], "invalid_review_json")
            self.assertNotIn("123456", answer)
            self.assertFalse(metadata["reviewed"])
            self.assertEqual(metadata["raw_review_response"], raw)
            self.assertTrue(metadata["review_validation_error"]["message"])
            self.assertEqual(metadata["review_validation_error"]["type"],
                             "json_parse" if raw == "Dit is geen JSON" else "schema_validation")
            if raw == "Dit is geen JSON":
                self.assertEqual(metadata["review_validation_error"]["line"], 1)
        self.rag.llm_model_func = AsyncMock(side_effect=RuntimeError("Provider unavailable"))
        answer, metadata = await review_answer(self.rag, self.case, "paths", secret_draft)
        self.assertEqual(metadata["fallback_reason"], "review_api_error")
        self.assertTrue(metadata["usage"]["estimated"])
        self.assertNotIn("123456", answer)
        self.assertNotIn("Provider unavailable", answer)

    async def test_dutch_fenced_json_is_accepted(self):
        answer = "De cijfers gaan over volwassenen in de genoemde onderzoeksperiode. [2]"
        self.response("", raw="```json\n"+json.dumps({"answer": answer, "corrections": []})+"\n```")
        text, metadata = await review_answer(self.rag, self.case, "paths", answer)
        self.assertEqual(text, answer)
        self.assertTrue(metadata["reviewed"])

    async def test_foreign_language_review_is_not_presented_as_dutch(self):
        self.response("The research examines adults in the Netherlands and does not establish any causal relationship between the variables. [2]")
        answer, metadata = await review_answer(self.rag, self.case, "paths", "Concept [2]")
        self.assertEqual(metadata["fallback_reason"], "non_dutch_review")
        self.assertFalse(metadata["reviewed"])

    def test_date_age_ranges_and_published_totals_are_not_calculations(self):
        self.assertEqual(arithmetic_violations("Onderzoek in 2019-2024 en 2024/2025, bij 25 - 64 jaar. Het gepubliceerde totaal is 100%. [1]"), [])
        for text in ("46 - 8", "46−8", "46 + 8 = 54", "46/8", "46 keer 8", "38 procentpunten", "38 pp"):
            self.assertTrue(arithmetic_violations(text), text)

    def test_published_percentage_points_need_the_correct_local_citation(self):
        evidence = {"1": "Het rapport vermeldt letterlijk 3,5 procentpunten.", "2": "Andere uitkomsten."}
        self.assertEqual(arithmetic_violations("De gepubliceerde verandering is 3,5 procentpunten. [1]", evidence), [])
        self.assertTrue(arithmetic_violations("De verandering is 3,5 procentpunten. [2]", evidence))
        self.assertTrue(arithmetic_violations("Eerste alinea. [1]\n\nDe verandering is 3,5 procentpunten. [2]", evidence))

    def test_markdown_and_compact_percent_subtraction_cannot_bypass_guard(self):
        for text in ("**38** procentpunten [1]", "**38** **procentpunten** [1]",
                     "*38* procentpunten [1]", "`38` procentpunten [1]",
                     "38 procentpunten (46%-8%) [1]", "46%-8% [1]",
                     "**46%**-**8%** [1]", "<strong>38</strong> procentpunten [1]"):
            self.assertTrue(arithmetic_violations(text), text)
        self.assertEqual(arithmetic_violations("In **2019-2024** was het gepubliceerde totaal **100%**. [1]"), [])



if __name__ == "__main__": unittest.main()

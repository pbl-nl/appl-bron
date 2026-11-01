"""Scope isolation and question routing; no model/network calls or corpus writes."""
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import networkx as nx
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from evidence_retrieval import ANSWER_INSTRUCTIONS, PLANNER, EvidenceRetriever, detect_needs


class VectorStore:
    """Exercise the real PostgreSQL adapter using a scoped row-provider fixture."""
    def __init__(self, data, matrix):
        from backend.runtime import DatabaseVectors
        async def fetch(sql, collection, namespace, allowed, key):
            return [{'payload': row, 'embedding': vector} for row, vector in zip(data, matrix)
                    if row.get(key) in allowed]
        store = SimpleNamespace(vector_extension=False, pool=SimpleNamespace(fetch=fetch))
        self.rank = DatabaseVectors(store, '00000000-0000-0000-0000-000000000001', 'test').rank
        self.query = AsyncMock(side_effect=AssertionError('Unfiltered vector query is forbidden'))


class ScopeTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        (self.root / "evidence_store").mkdir()
        docs = [{"pdf_url": "https://scp.test/one.pdf", "title": "Eerste bron", "filename": "one.pdf"},
                {"pdf_url": "https://scp.test/two.pdf", "title": "UITGESLOTEN BRON", "filename": "two.pdf"}]
        for number, doc in enumerate(docs, 1):
            doc.update(sha256=str(number)*64, document_id=number)
        (self.root / "evidence_store/provenance.json").write_text("{}", encoding="utf8")
        self.chunks = {
            "c1": {"file_path": docs[0]["pdf_url"], "content": "[Publicatie: Eerste bron | PDF-pagina 5] Tabel 1.1 toont de groep. Gepubliceerde cijfers met juiste populatie. "},
            "c2": {"file_path": docs[1]["pdf_url"], "content": "[Publicatie: UITGESLOTEN BRON | PDF-pagina 5] GEHEIME TOELICHTING groep cijfers onderzoeksmethoden respondenten. "},
            "c3": {"file_path": docs[0]["pdf_url"], "content": "[Publicatie: Eerste bron | PDF-pagina 6] Oorspronkelijke toelichting op tabel 1.1. Niet alle groepen zijn vergelijkbaar. "},
            "c4": {"file_path": docs[0]["pdf_url"], "content": "[Publicatie: Eerste bron | PDF-pagina 2] Onderzoeksmethoden. Selectie van respondenten voor interviews; beperkingen van de steekproef. "},
        }
        self.records = [
            {"id": "m1", "pdf_url": docs[0]["pdf_url"], "title": "Eerste bron", "labels": ["tabel 1 1"], "embedding": [.8, .2],
             "fragments": [{"pdf_page": 5, "item": {"rows": [["groep", 40], ["onbekend", "."]], "footnotes": ["Gepubliceerde noemer."]}}]},
            {"id": "m2", "pdf_url": docs[1]["pdf_url"], "title": "UITGESLOTEN BRON", "labels": ["tabel 2 1"], "embedding": [1, 0],
             "fragments": [{"pdf_page": 5, "item": {"rows": [["GEHEIME MEDIA", 99]]}}]},
        ]
        async def embedding(queries):
            return [[1., 0.] for _ in queries]
        self.rag = SimpleNamespace(embedding_func=AsyncMock(side_effect=embedding),
            tokenizer=SimpleNamespace(encode=lambda text: text.split()),
            chunks_vdb=VectorStore([{"__id__": cid} for cid in self.chunks], [[.8,.2], [1,0], [.7,.3], [.6,.4]]),
            entities_vdb=VectorStore([{"entity_name": n} for n in ["Groep Alpha", "Geheime brug", "Groep Beta"]], [[.8,.2],[1,0],[.7,.3]]))
        self.graph = nx.Graph()
        self.graph.add_node("Groep Alpha", source_id="c1")
        self.graph.add_node("Geheime brug", source_id="c2")
        self.graph.add_node("Groep Beta", source_id="c3")
        self.graph.add_node("Gemengde brug", source_id="c1<SEP>c2")
        self.graph.add_edge("Groep Alpha", "Geheime brug", source_id="c2", weight=1)
        self.graph.add_edge("Geheime brug", "Groep Beta", source_id="c2", weight=1)
        self.graph.add_edge("Groep Alpha", "Groep Beta", source_id="c2", weight=1)
        self.graph.add_edge("Groep Alpha", "Gemengde brug", source_id="c2", weight=1)
        self.graph.add_edge("Gemengde brug", "Groep Beta", source_id="c3", weight=1)

        class Passages:
            def __init__(inner, root, chunks, catalog=None):
                inner.chunks = chunks
            def split_chunk(inner, cid):
                text = inner.chunks[cid]["content"]
                middle = text.index("]") + 2
                number = 2 if cid == "c2" else 1
                return [{"evidence_id": f"passage-{cid}-{i}", "parent_chunk_id": cid,
                         "document": number, "title": docs[number-1]["title"],
                         "file_path": docs[number-1]["pdf_url"], "pages": [5], "text": part}
                        for i, part in enumerate([text[:middle], text[middle:]])]
        catalog = SimpleNamespace(by_id={i:doc for i,doc in enumerate(docs,1)},
            by_file_path={doc['pdf_url']:(i,doc) for i,doc in enumerate(docs,1)},
            chunk_documents={cid:2 if cid=='c2' else 1 for cid in self.chunks}, version='fixture')
        with patch("evidence_retrieval.PassageIndex", Passages):
            self.retriever = EvidenceRetriever(self.rag, self.root, self.chunks, self.graph,
                                              SimpleNamespace(records=lambda: self.records), catalog=catalog)

    def tearDown(self):
        self.directory.cleanup()

    def request(self, **changes):
        values = dict(query="Hoe groot is de groep?", document_ids=[1], retrieval_strategy="fused",
                      conversation_history=[], use_paths=False, evidence_budget=10000)
        values.update(changes)
        return SimpleNamespace(**values)

    async def test_filters_dense_lexical_and_media_before_ranking(self):
        text, media = await self.retriever.search(["groep cijfers onderzoeksmethoden"], [1])
        self.assertEqual(set(text), {"c1", "c3", "c4"})
        self.assertEqual(set(media), {"m1"})
        self.rag.chunks_vdb.query.assert_not_called()
        # Excluded rows even dominate the global top position; allowed rows still survive.
        ranks = await self.retriever.dense_ranks(self.rag.chunks_vdb, [[1,0]], {"c1"}, limit=1)
        self.assertEqual(ranks, [["c1"]])

    async def test_empty_selection_does_not_search_or_call_model(self):
        progress = AsyncMock()
        with patch("evidence_retrieval.json_call", new_callable=AsyncMock) as model:
            result = await self.retriever.retrieve(self.request(document_ids=[], retrieval_strategy="iterative"), progress=progress)
        self.assertEqual(result["evidence"], [])
        self.assertEqual(result["document_ids"], [])
        self.rag.embedding_func.assert_not_called()
        model.assert_not_called()
        progress.assert_not_called()

    async def test_none_means_all_but_invalid_ids_fail_closed(self):
        text, media = await self.retriever.search(["groep"], None)
        self.assertIn("c2", text)
        self.assertIn("m2", media)
        for ids in [[0], [3], [True], ["1"], "1"]:
            with self.assertRaises(ValueError):
                await self.retriever.retrieve(self.request(document_ids=ids))

    async def test_graph_cannot_bridge_through_excluded_edges_or_nodes(self):
        scoped = self.retriever.scoped_graph({"c1", "c3", "c4"})
        self.assertNotIn("Geheime brug", scoped)
        self.assertNotIn(("Groep Alpha", "Groep Beta"), scoped.edges)
        self.assertNotIn(("Groep Alpha", "Gemengde brug"), scoped.edges)
        ids, graph = await self.retriever.graph_sources(["Groep Alpha en Groep Beta"], {}, [1])
        self.assertNotIn("c2", ids)
        self.assertNotIn("Geheime brug", graph["seeds"])
        for path in graph["candidate_paths"]:
            self.assertNotIn("Geheime brug", path["nodes"])
            self.assertTrue(all("c2" not in sources for sources in path["edge_source_ids"]))
        self.rag.entities_vdb.query.assert_not_called()

    async def test_table_kept_intact_with_original_scoped_context_and_passage_units(self):
        result = await self.retriever.retrieve(self.request())
        self.assertTrue(all(r["document"] == 1 for r in result["evidence"]))
        self.assertNotIn("GEHEIME", result["context"])
        self.assertIn("Oorspronkelijke toelichting", result["context"])
        media = next(r for r in result["evidence"] if r["kind"] == "media")
        self.assertEqual(set(media["context_chunk_ids"]), {"c1", "c3"})
        self.assertIn('"footnotes": ["Gepubliceerde noemer."]', result["context"])
        self.assertIn('"onbekend", "."', result["context"])
        self.assertIn("c1", result["admitted_parent_chunk_ids"])
        c1 = [r for r in result["evidence"] if r.get("parent_chunk_id") == "c1"]
        self.assertEqual(len(c1), 2)
        self.assertTrue(all(r["evidence_id"].startswith("passage-") for r in c1))

    async def test_full_prebounded_history_routing_progress_and_method_candidates(self):
        history = [{"role": "user", "content": f"Eerder onderwerp {n}"} for n in range(8)]
        planner = {"resolved_query": "Hoe groot is de groep en hoe is die onderzocht?",
                   "queries": ["groep"], "needs": {}, "aspects": ["omvang", "methode"], "context": "Verwijzing naar de genoemde groep"}
        progress = AsyncMock()
        with patch("evidence_retrieval.json_call", new_callable=AsyncMock,
                   side_effect=[planner, {"text_ids": ["c1"], "media_ids": ["m1"]}]) as model:
            result = await self.retriever.retrieve(self.request(query="Hoe zit dat bij die groep?", retrieval_strategy="reranked", conversation_history=history), progress=progress)
        self.assertEqual(model.call_args_list[0].args[2]["history"], history)
        self.assertEqual(result["queries"][0], "Hoe zit dat bij die groep?")
        self.assertTrue(result["plan"]["needs"]["quantitative"])
        self.assertTrue(result["plan"]["needs"]["methods"])
        self.assertTrue(any("gepubliceerde cijfers" in q for q in result["queries"]))
        self.assertIn("c4", result["candidate_text_ids"])
        self.assertIn("c4", result["admitted_parent_chunk_ids"])
        self.assertEqual({call.args[0] for call in progress.call_args_list}, {"planning", "searching", "methods", "tables", "selecting"})

    async def test_graph_admission_uses_parent_ids_after_passage_splitting(self):
        self.graph.add_edge("Groep Alpha", "Groep Beta", source_id="c1<SEP>c3", weight=1)
        request = self.request(query="Groep Alpha en Groep Beta", retrieval_strategy="graph", use_paths=True)
        with patch("evidence_retrieval.json_call", new_callable=AsyncMock, return_value={"queries": []}):
            result = await self.retriever.retrieve(request)
        self.assertTrue(result["graph"]["supported_paths"])
        self.assertTrue(set(result["graph"]["admitted_graph_sources"]) <= {"c1", "c3"})
        self.assertTrue(all(r["evidence_id"].startswith("passage-") for r in result["evidence"] if r["kind"] == "text"))

    async def test_insufficient_budget_does_not_truncate_table_or_footnotes(self):
        self.records[0]["fragments"][0]["item"]["footnotes"] = ["Toelichting " * 100]
        result = await self.retriever.retrieve(self.request(evidence_budget=30))
        self.assertFalse(any(r["kind"] == "media" for r in result["evidence"]))
        self.assertNotIn('"rows"', result["context"])
        self.assertEqual(result["exploration"]["omitted_tables"][0]["evidence_id"], "m1")
        self.assertEqual(result["media_decisions"][0]["status"], "budget")
        self.assertNotIn("m2", str(result["exploration"]))

    async def test_one_hop_finds_neighbor_with_single_seed_and_scoped_sources(self):
        self.graph.add_edge("Groep Alpha", "Groep Beta", source_id="c1<SEP>c3", weight=1)
        self.rag.entities_vdb = VectorStore([], [])
        _, paths = await self.retriever.graph_sources(["Groep Alpha"], {}, [1])
        _, neighbors = await self.retriever.graph_sources(["Groep Alpha"], {}, [1], traversal="neighbors")
        self.assertEqual(paths["candidate_paths"], [])
        self.assertEqual(neighbors["candidate_paths"][0]["nodes"], ["Groep Alpha", "Groep Beta"])
        self.assertEqual(neighbors["max_hops"], 1)
        self.assertNotIn("c2", str(neighbors["candidate_paths"]))

    async def test_reverse_lookup_seeds_from_retrieved_sources_without_scope_leak(self):
        self.rag.entities_vdb = VectorStore([], [])
        _, info = await self.retriever.graph_sources(["Onbekende zoekterm"], {"c3": 1, "c2": 100}, [1], traversal="source_seeded")
        self.assertEqual(info["seeds"], ["Groep Beta"])
        self.assertEqual(info["traversal"], "source_seeded")
        self.assertNotIn("Geheime brug", str(info))

    async def test_changed_graph_arm_reselects_instead_of_reusing_old_selection(self):
        base = {"document_ids": [1], "queries": ["groep"], "plan": {},
                "search_scores": {"text": {"c1": 1}, "media": {}},
                "selection": {"text_ids": ["c4"], "media_ids": []}, "graph_enabled": False}
        with patch("evidence_retrieval.json_call", new_callable=AsyncMock,
                   return_value={"text_ids": ["c1"], "media_ids": []}) as model:
            result = await self.retriever.retrieve(self.request(query="groep", retrieval_strategy="reranked",
                use_paths=True, graph_traversal="neighbors"), base)
        model.assert_awaited_once()
        self.assertEqual(result["selection"]["text_ids"], ["c1"])

    async def test_stale_passage_sidecar_cannot_add_an_excluded_document(self):
        original = self.retriever.passages.split_chunk
        def wrong_source(cid):
            units = original(cid)
            units[0]["document"] = 2
            return units
        self.retriever.passages.split_chunk = wrong_source
        with self.assertRaisesRegex(ValueError, "Bronpassages passen niet"):
            await self.retriever.retrieve(self.request())

    async def test_cached_selection_is_scoped_and_never_mutated(self):
        base = {"document_ids": [1], "queries": ["groep"], "plan": {"aspects": ["omvang"]},
                "search_scores": {"text": {"c2": 10, "c1": 1}, "media": {"m2": 10, "m1": 1}},
                "selection": {"text_ids": ["c2", "c1"], "media_ids": ["m2", "m1"]}}
        original = copy.deepcopy(base)
        result = await self.retriever.retrieve(self.request(retrieval_strategy="reranked"), base=base)
        self.assertEqual(base, original)
        self.assertEqual(set(result["search_scores"]["text"]), {"c1"})
        self.assertNotIn("c2", result["selection"]["text_ids"])
        self.assertNotIn("m2", result["selection"]["media_ids"])
        self.assertTrue(all(r["document"] == 1 for r in result["evidence"]))
        with self.assertRaises(ValueError):
            await self.retriever.retrieve(self.request(document_ids=[2]), base=base)

    async def test_method_section_retains_adjacent_missing_voice_before_large_media(self):
        self.chunks["c4"].update(chunk_order_index=0, content=
            "[Publicatie: Eerste bron | PDF-pagina 2] 1.2 Onderzoeksmethoden\n"
            "Interviews en focusgroepen met respondenten vormden de steekproef. ")
        # Continuation has little method vocabulary; the explicit contact failure
        # must still survive a selector that only picked the method-rich anchor.
        self.chunks["c3"].update(chunk_order_index=1, content=
            "[Publicatie: Eerste bron | PDF-pagina 3] Een gepland perspectief ontbrak. "
            "Deze deelnemers konden niet worden bereikt. Daardoor blijft hun ervaring onbekend. ")
        self.chunks["c1"]["chunk_order_index"] = 4
        self.retriever.chunk_pages["c3"] = {3}
        self.records[0]["fragments"][0]["item"]["footnotes"] = ["Lange oorspronkelijke toelichting " * 120]
        base = {"document_ids": [1], "queries": ["Welke ervaringen ontbreken in het onderzoek?"],
                "plan": {"needs": {"methods": True}},
                "search_scores": {"text": {"c4": 2, "c1": 1}, "media": {"m1": 1}},
                "selection": {"text_ids": ["c4"], "media_ids": ["m1"]}}
        with patch("evidence_retrieval.json_call", new_callable=AsyncMock) as model:
            result = await self.retriever.retrieve(self.request(query=base["queries"][0],
                retrieval_strategy="reranked", evidence_budget=180), base=base)
        self.assertEqual(result["admitted_parent_chunk_ids"], ["c3", "c4"])
        self.assertIn("konden niet worden bereikt", result["context"])
        self.assertNotIn("GEHEIME", result["context"])
        self.assertLessEqual(result["tokens"], 180)
        self.assertEqual(len([r for r in result["evidence"] if r.get("parent_chunk_id") == "c3"]), 2)
        model.assert_not_called()
        self.rag.embedding_func.assert_not_called()

    def test_method_neighbourhood_does_not_bridge_order_gaps_or_scope(self):
        self.chunks["c4"].update(chunk_order_index=0, content=
            "[Publicatie: Eerste bron | PDF-pagina 2] Onderzoeksmethoden\nInterviews met respondenten.")
        self.chunks["c3"].update(chunk_order_index=2, content=
            "[Publicatie: Eerste bron | PDF-pagina 3] Deze mensen konden niet worden bereikt.")
        self.chunks["c1"]["chunk_order_index"] = 5
        self.retriever.chunk_pages["c3"] = {3}
        allowed, _ = self.retriever.scope([1])
        ids = self.retriever.method_candidates({"c4": 2, "c2": 100}, {}, allowed, ["Welke stemmen ontbreken?"])
        self.assertIn("c4", ids)
        self.assertNotIn("c3", ids)
        self.assertNotIn("c2", ids)

    def test_implicit_numeric_methods_and_no_calculations_prompt(self):
        self.assertTrue(detect_needs("Welke verschillen zijn er tussen mannen en vrouwen?")["quantitative"])
        self.assertTrue(detect_needs("Wat levert voor ouderen het meest op?")["quantitative"])
        self.assertTrue(detect_needs("Welke mensen zijn daarbij bekeken en hoe breed gelden de conclusies?")["methods"])
        self.assertTrue(detect_needs("Hoe verhoudt dit zich tot de andere groep?")["comparison"])
        self.assertIn("geen nieuwe\ntabelberekeningen", ANSWER_INSTRUCTIONS)
        self.assertIn("Verzin geen rapporttitels, tabelnummers, feiten of gewenste antwoorden", PLANNER)


if __name__ == "__main__":
    unittest.main()

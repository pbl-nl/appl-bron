import unittest
import networkx as nx
from backend.pipeline.related_exploration import concept_paths, source_concepts


class RelatedExplorationTest(unittest.TestCase):
    def test_omit_document_objects_and_keep_distinct_concepts_with_original_provenance(self):
        def path(nodes):
            return {"nodes": nodes, "edge_source_ids": [["real-source"]], "score": 1}
        good = path(["Mantelzorger", "Partner"])
        paths = [path(["Figuur 3.7", "Mantelzorger"]), path(["Rapporttitel", "Partner"]),
                 path(["Mantelzorger", "Partner", "Zorgdruk"]), good,
                 path(["Partner", "Mantelzorger"]), path(["Werk", "Zorgdruk"])]
        selected = concept_paths(paths, ["Rapporttitel"])
        self.assertEqual(len(selected), 2)
        self.assertIs(selected[0], good)
        self.assertEqual(selected[0]["edge_source_ids"], [["real-source"]])

    def test_direct_source_concepts_require_query_overlap_and_evidence(self):
        graph = nx.Graph()
        graph.add_edge("Persoonlijke verzorging", "Partner", source_id="admitted")
        graph.add_edge("Werk", "Armoede", source_id="unrelated")
        graph.add_edge("Persoonlijke verzorging", "SCP", source_id="publisher")
        graph.add_edge("Persoonlijke verzorging", "Onbewezen")
        paths = source_concepts(graph, "Persoonlijke verzorging van een partner")
        self.assertEqual(len(paths), 1)
        self.assertEqual(paths[0]["edge_source_ids"], [["admitted"]])


if __name__ == '__main__':
    unittest.main()

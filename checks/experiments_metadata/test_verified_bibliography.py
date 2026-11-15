"""Contract checks for the optional resolver prototype, independent of the gold set."""
import unittest
from verified_bibliography import VerifiedBibliography

class Tokens:
    def encode(self,text):return list(text)

class VerifiedBibliographyTests(unittest.TestCase):
    def setUp(self):
        self.sha='a'*64
        self.record={'id':77,'sha256':self.sha,'title':'Eerste onderzoek','title_aliases':['Eerste onderzoek'],'pages':4,'author_page':2,
                     'authors':['Anna Auteur'],'corporate_authors':[],'authorship_basis':'own title page'}
        self.catalog={1:{'sha256':self.sha,'pages':4}}
        self.resolver=VerifiedBibliography({'documents':[self.record]},self.catalog)
        self.units=[{'evidence_id':'passage-one','document':1,'pages':[2],'text':'Eerste onderzoek. Anna Auteur.', 'pdf_sha256':self.sha}]
    def resolve(self,query,**kwargs):
        return self.resolver.resolve(query,{1},self.units,Tokens(),**kwargs)
    def test_default_is_off(self):self.assertIsNone(self.resolve('Wie is auteur van Eerste onderzoek?'))
    def test_hash_binds_to_live_id_and_evidence(self):
        result=self.resolve('Wie is auteur van Eerste onderzoek?',enabled=True)
        self.assertEqual(result.document_ids,(1,));self.assertEqual(result.source_ids,('passage-one',))
        self.assertFalse(result.audit['ready_answer'])
    def test_substantive_query_falls_back(self):self.assertIsNone(self.resolve('Wat zijn de bevindingen van Eerste onderzoek?',enabled=True))
    def test_unknown_author_falls_back(self):self.assertIsNone(self.resolve('Welke rapporten schreef Onbekende Persoon?',enabled=True))
    def test_scope_is_not_widened(self):
        self.assertIsNone(self.resolver.resolve('Wie is auteur van Eerste onderzoek?',set(),self.units,Tokens(),enabled=True))
    def test_unverified_hash_is_not_routed(self):
        resolver=VerifiedBibliography({'documents':[self.record]},{1:{'sha256':'b'*64,'pages':4}})
        self.assertIsNone(resolver.resolve('Wie is auteur van Eerste onderzoek?',{1},self.units,Tokens(),enabled=True))
    def test_incomplete_or_overbudget_bundle_falls_back(self):
        self.assertIsNone(self.resolve('Wie is auteur van Eerste onderzoek?',enabled=True,token_budget=5))
        self.units[0]['text']='Eerste onderzoek'
        self.assertIsNone(self.resolve('Wie is auteur van Eerste onderzoek?',enabled=True))
    def test_graph_is_separate_typed_projection(self):
        edges=self.resolver.typed_projection(self.units)
        self.assertEqual({e['type'] for e in edges},{'PERSON_AUTHOR','CONTAINS'})
        self.assertEqual(next(e for e in edges if e['type']=='PERSON_AUTHOR')['pdf_page'],2)

if __name__=='__main__':unittest.main()

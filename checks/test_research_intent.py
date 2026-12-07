"""Missing context can require clarification without invented antecedents."""
import unittest
from backend.pipeline.research_intent import validate_ambiguity


class ResearchIntentTests(unittest.TestCase):
    def validate(self, ambiguity, history=None):
        return validate_ambiguity({'ambiguity':ambiguity}, history or [])

    def test_missing_referent_with_no_alternatives_is_valid_clarification(self):
        result=self.validate({'status':'clarification_needed','reason':'missing_referent',
            'alternatives':[],'clarification_question':'Welke norm bedoel je?'})
        self.assertEqual(result['status'],'clarification_needed')
        self.assertEqual(result['alternatives'],[])

    def test_assistant_introduced_options_can_be_attributed_as_context_only(self):
        history=[{'role':'user','content':'Welke bron kan ik gebruiken?'},
                 {'role':'assistant','content':'Er zijn twee opties: het panelonderzoek en de registerstudie.'}]
        result=self.validate({'status':'conditional_answer','reason':'ambiguous_referent','alternatives':[
            {'referent':'panelonderzoek','history_turn':1,'quote':'het panelonderzoek'},
            {'referent':'registerstudie','history_turn':1,'quote':'de registerstudie'}]},history)
        self.assertEqual(result['status'],'conditional_answer')
        self.assertTrue(all(row['context_only'] and row['role']=='assistant' for row in result['alternatives']))

    def test_duplicate_alternative_cannot_fake_two_distinct_antecedents(self):
        history=[{'role':'user','content':'Het panelonderzoek.'}]
        alternative={'referent':'panel','user_turn':0,'quote':'panelonderzoek'}
        result=self.validate({'status':'conditional_answer','alternatives':[alternative,alternative]},history)
        self.assertEqual(result['status'],'unvalidated')

    def test_clarification_requires_a_concrete_question_and_valid_reason(self):
        for question in ['',None,{},'a'*501]:
            result=self.validate({'status':'clarification_needed','reason':'missing_referent',
                'alternatives':[],'clarification_question':question})
            self.assertEqual(result['status'],'unvalidated')

    def test_malformed_alternatives_never_raise_or_validate(self):
        for alternatives in [None,'two options',{'x':1},[{}, {}, {}]]:
            result=self.validate({'status':'conditional_answer','alternatives':alternatives})
            self.assertEqual(result['status'],'unvalidated')

    def test_legacy_user_attribution_cannot_be_relabelled_as_assistant_history(self):
        history=[{'role':'assistant','content':'Optie A en optie B.'}]
        result=self.validate({'status':'conditional_answer','alternatives':[
            {'referent':'A','user_turn':0,'quote':'Optie A'},
            {'referent':'B','user_turn':0,'quote':'optie B'}]},history)
        self.assertEqual(result['status'],'unvalidated')


if __name__=='__main__':unittest.main()

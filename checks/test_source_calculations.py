import sys
from pathlib import Path
import unittest
from unittest.mock import AsyncMock,patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from backend.pipeline.source_calculations import validate_calculation,parse_literal,requested_calculation,displayed_calculations

def plan(operation='difference'):
    return {'operation':operation,'published_result':False,'comparable':True,'quantity_type':'count','unit':'users',
        'aggregation_basis':'listed_components','comparability':'Two named dataset counts requested for comparison.',
        'operands':[{'reference_id':'1','quote':'Twitter15 users 190,868','label':'Twitter15','literal':'190,868','decimal_separator':'.','unit':'users'},
                    {'reference_id':'2','quote':'Twitter16 users 115,036','label':'Twitter16','literal':'115,036','decimal_separator':'.','unit':'users'}]}
EVIDENCE={'1':'Twitter15 users 190,868','2':'Twitter16 users 115,036'}

class CalculationTest(unittest.TestCase):
    def test_difference_is_deterministic_and_source_bound(self):
        result=validate_calculation('What is the difference between the two counts?',plan(),EVIDENCE)
        self.assertEqual(result['result'],'75832');self.assertEqual(result['reference_ids'],['1','2'])
    def test_mean_of_source_percentages(self):
        p=plan('mean');p.update(unit='%',quantity_type='measure',aggregation_basis='same_metric_across_groups')
        for row,number,label in zip(p['operands'],['20.8','15.9'],['Twitter15','Twitter16']):
            row.update(literal=number,unit='%',quote=f'{label} recall improvement {number}%')
        sources={row['reference_id']:row['quote'] for row in p['operands']}
        self.assertEqual(validate_calculation('Compute the average recall improvement across both datasets.',p,sources)['result'],'18.35')
    def test_unknown_source_is_rejected(self):
        p=plan();p['operands'][0]['reference_id']='99'
        with self.assertRaises(ValueError):validate_calculation('Calculate the difference.',p,EVIDENCE)
    def test_value_not_in_source_is_rejected(self):
        p=plan();p['operands'][0]['literal']='999'
        with self.assertRaises(ValueError):validate_calculation('Calculate the difference.',p,EVIDENCE)
    def test_no_implicit_population_arithmetic(self):
        self.assertFalse(requested_calculation('Hoeveel mensen geven mantelzorg?'))
        with self.assertRaises(ValueError):validate_calculation('Hoeveel mensen geven mantelzorg?',plan(),EVIDENCE)
    def test_missing_and_mismatched_units_are_rejected(self):
        p=plan();p['operands'][1]['unit']='percent'
        with self.assertRaises(ValueError):validate_calculation('Calculate the difference.',p,EVIDENCE)
    def test_overlapping_sums_are_rejected(self):
        p=plan('sum');p['aggregation_basis']='overlapping_groups'
        with self.assertRaises(ValueError):validate_calculation('Calculate the total.',p,EVIDENCE)
    def test_locale_is_explicit_and_count_misparse_is_rejected(self):
        self.assertEqual(str(parse_literal('1.234,5',',')),'1234.5')
        p=plan();p['operands'][0]['decimal_separator']=','
        with self.assertRaises(ValueError):validate_calculation('Calculate the difference.',p,EVIDENCE)
    def test_expressions_and_partial_numbers_are_rejected(self):
        for text in ['1+2','1e4','1,23,456','12.3.4']:
            with self.assertRaises(ValueError):parse_literal(text,'.')
    def test_split_label_requires_same_original_parent(self):
        p=plan();p['operands'][0].update(label_reference_id='3',quote='users 190,868')
        evidence={**EVIDENCE,'1':'users 190,868','3':'Twitter15'}
        with self.assertRaises(ValueError):validate_calculation('Calculate the difference.',p,evidence,{'1':'a','2':'b','3':'c'})
        result=validate_calculation('Calculate the difference.',p,evidence,{'1':'a','2':'b','3':'a'})
        self.assertEqual(result['result'],'75832');self.assertIn('3',result['reference_ids'])
    def test_duplicate_value_from_two_units_of_same_parent_is_rejected(self):
        p=plan('sum');p['operands'][1]={**p['operands'][0],'reference_id':'2'}
        with self.assertRaises(ValueError):
            validate_calculation('Calculate the total.',p,{'1':EVIDENCE['1'],'2':EVIDENCE['1']},{'1':'a','2':'a'})
    def test_redundant_foreign_header_is_replaced_by_verified_local_label(self):
        p=plan();p['operands'][0]['label_reference_id']='3'
        result=validate_calculation('Calculate the difference.',p,{**EVIDENCE,'3':'Other unrelated header'}, {'1':'a','2':'b','3':'c'})
        self.assertEqual(result['operands'][0]['label_reference_id'],'1')
        self.assertNotIn('3',result['reference_ids'])
    def test_malformed_model_plan_is_rejected(self):
        for field,value in [('unit',[]),('operands',[None,None]),('quantity_type','unknown')]:
            p=plan();p[field]=value
            with self.assertRaises(ValueError):validate_calculation('Calculate the difference.',p,EVIDENCE)
    def test_omitted_or_unlabelled_result_is_not_shown_in_calculation_panel(self):
        ledger=[validate_calculation('Calculate the difference.',plan(),EVIDENCE)]
        self.assertEqual(displayed_calculations('De vergelijking kan niet worden gemaakt.',ledger),[])
        self.assertEqual(displayed_calculations('De bron vermeldt 75.832 gebruikers.',ledger),[])
        self.assertEqual(displayed_calculations('Het berekende verschil is 75.832 gebruikers. [1]',ledger),ledger)

class CalculationPlanningTest(unittest.IsolatedAsyncioTestCase):
    async def test_json_mode_and_bounded_malformed_json_retry(self):
        import json
        from backend.pipeline.source_calculations import prepare_calculation
        error=json.JSONDecodeError('Malformed model response','',0)
        with patch('backend.pipeline.evidence_retrieval.json_call',AsyncMock(side_effect=[error,plan()])) as call:
            result=await prepare_calculation(None,'Calculate the difference.',EVIDENCE)
            self.assertEqual(result['calculations'][0]['result'],'75832')
            self.assertEqual(call.await_count,2)
            self.assertEqual(call.call_args.kwargs['response_format'],{'type':'json_object'})
        with patch('backend.pipeline.evidence_retrieval.json_call',AsyncMock(side_effect=[error,error])) as call:
            result=await prepare_calculation(None,'Calculate the difference.',EVIDENCE)
            self.assertEqual(result['status'],'unavailable');self.assertEqual(result['calculations'],[])
            self.assertEqual(call.await_count,2)

if __name__=='__main__':unittest.main()

import unittest
from unittest.mock import patch
from project import records, read, DATA, key, evaluate_one, metrics

class Tests(unittest.TestCase):
    def test_inputs(self):
        rs=records(); p=read(DATA/'extracted_claims.jsonl'); a=read(DATA/'reference_annotations.jsonl')
        self.assertEqual(len(rs),113); self.assertEqual(set(rs),{key(x) for x in p}); self.assertEqual(sum(len(x['claims']) for x in p),218)
        self.assertTrue(all(rs[key(x)]['sentence']==x['original_sentence'] for x in a))
    def test_metrics(self):
        r={'claims':[1,2], 'entailment':[{'label':'ENTAILED'},{'label':'NOT_ENTAILED'}], 'context':[{'label':'SELF_CONTAINED'},{'label':'INCONCLUSIVE'}], 'coverage':[{'verifiability':v,'label':l} for v,l in [('VERIFIABLE','EXPLICIT'),('VERIFIABLE','IMPLICIT'),('VERIFIABLE','NOT_COVERED'),('VERIFIABLE','INCONCLUSIVE'),('UNVERIFIABLE','IMPLICIT'),('UNVERIFIABLE','EXPLICIT')]]}
        m=metrics([r]); self.assertEqual(m['coverage_verifiable'],.5); self.assertEqual(m['fidelity'],.5); self.assertEqual(m['context_diagnostic'],.5); self.assertEqual(m['coverage_counts']['TN'],1); self.assertEqual(m['coverage_counts']['FP'],1)
    def test_joint_coverage_and_failure(self):
        r={'sentence':'A owns B and C.','summary':'A owns B and C.'}; e={'status':'silver_candidate','elements':[{'id':'e0','text':'A owns B and C.','verifiability':'VERIFIABLE','checkable_text':'A owns B and C.'}]}; p={'claims':['A owns B.','A owns C.']}
        def fake(task,payload,model):
            if task=='coverage': return {'judgments':[{'id':'e0','label':'EXPLICIT','claim_ids':['c0','c1'],'reason':'Jointly stated'}]}
            if task=='entailment': return {'judgments':[{'id':c['id'],'label':'ENTAILED','reason':'supported'} for c in payload['claims']]}
            return {'judgments':[]}
        with patch('project.ask',side_effect=fake): result=evaluate_one(r,e,p,'mock')
        m=metrics([result]); self.assertEqual(m['coverage_verifiable'],1); self.assertEqual(m['context_diagnostic'],0); self.assertEqual(m['context_counts']['INCONCLUSIVE'],2)
    def test_empty(self):
        self.assertIsNone(metrics([])['fidelity'])
if __name__=='__main__': unittest.main()

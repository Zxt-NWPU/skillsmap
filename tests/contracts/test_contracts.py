import copy
import importlib.util
import json
import unittest
from pathlib import Path
from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError
from contract_validation import ROOT,SCHEMA,validate,validate_graph
EXAMPLES=ROOT/'packages/contracts/examples'
def fixture(name):return json.loads((EXAMPLES/(name+'.json')).read_text(encoding='utf-8'))
class ContractTests(unittest.TestCase):
    def test_ai_response_model_switch_preserves_old_replies(self):
        response=fixture('ai-chat-response')
        for model in ('glm-4.7-flash','glm-4.5-air'):
            response['model']=model
            validate(response,'AIChatResponse')
        response['model']='unapproved-model'
        with self.assertRaises(ValidationError):validate(response,'AIChatResponse')

    def test_ai_response_vision_switch_preserves_old_replies(self):
        response=fixture('ai-chat-response')
        for model in ('glm-4.6v-flash','glm-4.6v',None):
            response['vision_model']=model
            validate(response,'AIChatResponse')
        response['vision_model']='unapproved-vision'
        with self.assertRaises(ValidationError):validate(response,'AIChatResponse')

    def test_schema_and_examples(self):
        Draft202012Validator.check_schema(SCHEMA)
        for case in fixture('manifest'):
            with self.subTest(case=case['file']):
                value=json.loads((EXAMPLES/case['file']).read_text(encoding='utf-8'))
                if case['expected_valid']:validate(value,case['definition'])
                else:
                    with self.assertRaises(ValidationError):validate(value,case['definition'])
    def test_rule_review_cannot_pass_or_authorize_publication(self):
        review=fixture('rule-review-pending')
        validate(review,'RuleReview')
        for mutation in ({**review,'status':'passed'},
                         {**review,'authorized_for_publication':True}):
            with self.subTest(mutation=mutation),self.assertRaises(ValidationError):
                validate(mutation,'RuleReview')
    def test_graph_invariants(self):
        original=fixture('normal-graph');validate_graph(original)
        for mutation in ('duplicate','dangling','self','missing_source','prerequisite_cycle','composition_cycle'):
            g=copy.deepcopy(original)
            if mutation=='duplicate':g['nodes'].append(g['nodes'][0])
            if mutation=='dangling':g['edges'][0]['target_id']='unknown'
            if mutation=='self':g['edges'][0]['target_id']=g['edges'][0]['source_id']
            if mutation=='missing_source':g['nodes'][0]['evidence_refs']=['missing']
            if mutation.endswith('cycle'):
                relation=mutation.removesuffix('_cycle');g['edges']=[{**g['edges'][0],'relation':relation},{**g['edges'][0],'edge_id':'reverse','source_id':'node-goal','target_id':'node-basic','relation':relation}]
            with self.subTest(mutation=mutation),self.assertRaises(ValueError):validate_graph(g)
    def test_browser_cannot_submit_score_or_user_id(self):
        event=fixture('self-report')
        request={k:event[k] for k in ('goal_id','node_id','scope','note','occurred_at','supersedes_event_id')};validate(request,'SelfReportRequest')
        for key,value in [('user_id','another-user'),('assessment',fixture('partial-check')['assessment'])]:
            with self.subTest(key=key),self.assertRaises(ValidationError):validate({**request,key:value},'SelfReportRequest')
    def test_self_report_cannot_claim_assessment(self):
        event=fixture('self-report');event['assessment']=fixture('partial-check')['assessment']
        with self.assertRaises(ValidationError):validate(event,'LearnerEvent')
    def test_failed_and_success_jobs_have_results(self):
        base={'job_id':'job-demo','goal_id':'goal-demo','status':'succeeded','result_patch_id':None,'error':None,'warnings':[]}
        with self.assertRaises(ValidationError):validate(base,'Job')
        validate({**base,'result_patch_id':'patch-demo'},'Job')
        with self.assertRaises(ValidationError):validate({**base,'status':'failed'},'Job')
        error=fixture('version-conflict')
        validate({**base,'status':'degraded','result_patch_id':'patch-demo','error':error},'Job')
        for patch_id,failure in ((None,error),('patch-demo',None)):
            with self.subTest(patch_id=patch_id),self.assertRaises(ValidationError):
                validate({**base,'status':'degraded','result_patch_id':patch_id,'error':failure},'Job')
        with self.assertRaises(ValidationError):validate({**base,'result_patch_id':'patch-demo','error':error},'Job')
    def test_bad_date_and_patch_cannot_modify_progress(self):
        event=fixture('self-report');event['occurred_at']='not-a-date'
        with self.assertRaises(ValidationError):validate(event,'LearnerEvent')
        patch=fixture('expand-proposal');patch['operations']=[{'op':'set_mastery','node_id':'node-new'}]
        with self.assertRaises(ValidationError):validate(patch,'GraphPatch')
    def test_openapi_local_references_and_write_headers(self):
        api=json.loads((ROOT/'packages/contracts/api/openapi.json').read_text(encoding='utf-8'));self.assertEqual(api['openapi'],'3.1.1');ids=set()
        def walk(value):
            if isinstance(value,dict):
                if '$ref' in value:
                    self.assertTrue(value['$ref'].startswith('../schemas/skillsmap.schema.json#/$defs/'));self.assertIn(value['$ref'].split('/')[-1],SCHEMA['$defs'])
                for child in value.values():walk(child)
            elif isinstance(value,list):
                for child in value:walk(child)
        walk(api)
        for path,methods in api['paths'].items():
            for method,operation in methods.items():
                self.assertNotIn(operation['operationId'],ids);ids.add(operation['operationId'])
                if method!='get':
                    for header in (('X-CSRF-Token',) if operation.get('x-idempotency-exempt') else ('Idempotency-Key','X-CSRF-Token')):
                        self.assertTrue(any(p['name']==header and p['required'] for p in operation['parameters']))
    def test_generated_types_are_current(self):
        path=ROOT/'scripts/dev/generate_contract_types.py';spec=importlib.util.spec_from_file_location('generate_contract_types',path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        self.assertEqual(module.TARGET.read_text(encoding='utf-8'),module.generate())
    def test_generated_property_names_preserve_literal_paths(self):
        path=ROOT/'scripts/dev/generate_contract_types.py';spec=importlib.util.spec_from_file_location('generate_contract_types',path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        schema={'type':'object','properties':{'spec.title':{'type':'string'},'a"b':{'type':'integer'},'ordinary_name':{'type':'boolean'}},'required':['spec.title']}
        result=module.shape(schema)
        self.assertIn('"spec.title": string;',result)
        self.assertIn('"a\\"b"?: number;',result)
        self.assertIn('ordinary_name?: boolean;',result)
    def test_account_export_privacy_and_metadata(self):
        export=fixture('account-goal-export')
        validate(export,'AccountGoalExport')
        validate({**export,'learning_records_included':False,'learner_events':[]},'AccountGoalExport')
        for mutation in ('root','scope','record','privacy'):
            value=copy.deepcopy(export)
            if mutation=='root':value['csrf_token']='synthetic-extra'
            if mutation=='scope':value['graph']['nodes'][0]['scope']['api_key']='synthetic-extra'
            if mutation=='record':value['learner_events'][0]['password']='synthetic-extra'
            if mutation=='privacy':value['learning_records_included']=False
            with self.subTest(mutation=mutation),self.assertRaises(ValidationError):validate(value,'AccountGoalExport')
        api=json.loads((ROOT/'packages/contracts/api/openapi.json').read_text(encoding='utf-8'))
        self.assertEqual(api['info']['version'],SCHEMA['x-contract-version'])
if __name__=='__main__':unittest.main()

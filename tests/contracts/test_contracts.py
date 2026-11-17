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
    def test_study_constraints_and_operations_cannot_carry_mastery(self):
        config=dict(daily_minutes=30,days=14,focus_minutes=20)
        validate(config,'StudyConstraints')
        body=dict(snapshot_id='a'*64,operation='configure',constraints=config)
        validate(body,'LearningSprintRequest')
        validate(dict(snapshot_id='a'*64,operation='pause'),'LearningSprintRequest')
        for bad in [{**body,'snapshot_id':'old'},{**body,'mastered':['node']},
                    {**body,'operation':'pause'},{'snapshot_id':'a'*64,'operation':'configure'},
                    {**body,'constraints':{**config,'days':0}},{**body,'constraints':{**config,'daily_minutes':True}}]:
            with self.assertRaises(ValidationError):validate(bad,'LearningSprintRequest')
        validate(dict(constraints=config,request_quote='每天半小时'),'AgentSprintUpdate')
        with self.assertRaises(ValidationError):validate(dict(constraints=config,request_quote=''),'AgentSprintUpdate')

    def test_bridge_context_is_only_owned_identifiers_and_a_snapshot(self):
        context=dict(source_goal_id='source',bridge_id='c'*64,snapshot_id='a'*64)
        validate(context,'AgentBridgeContext')
        request=fixture('agent-message-request');request['bridge_context']=context
        validate(request,'AgentMessageRequest')
        for bad in [{**context,'owner_id':'another-user'},{**context,'snapshot_id':'old'},
                    {**context,'source_goal_id':None},{**context,'verified':True}]:
            with self.assertRaises(ValidationError):validate(bad,'AgentBridgeContext')
        proposal=dict(kind='answer',instruction='回答',target_graph_version=None,blind_spots={'mastered':['n']})
        with self.assertRaises(ValidationError):validate(proposal,'AgentActionProposal')

    def test_footprint_records_preserve_kind_and_unverified_feedback(self):
        q=fixture('agent-practice-question')
        feedback={**q,'stage':'feedback','feedback':'请检查长度。','answer':'3','outcome':'looks_correct'}
        record=dict(record_id='record',reference_id=q['record_id'],node_id='node',kind='exercise',
            status='current',created_at=q['created_at'],conversation_id='conversation',practice=feedback)
        validate(record,'LearningFootprintRecord')
        validate({**record,'kind':'project','practice':{**feedback,'activity':'project'}},'LearningFootprintRecord')
        for bad in [{**record,'kind':'project'},{**record,'kind':'self_report'},
                    {**record,'practice':q},{**record,'content_proof':'private'},
                    {**record,'practice':{**feedback,'independence':'independent'}}]:
            with self.assertRaises(ValidationError):validate(bad,'LearningFootprintRecord')
    def test_footprint_page_is_bounded_and_snapshot_typed(self):
        page=dict(goal_id='goal',goal_version=1,graph_version=0,working_patch_id=None,
            snapshot_id='a'*64,nodes=[],node_id=None,records=[],next_cursor=None)
        validate(page,'LearningFootprintMap')
        for bad in [{**page,'snapshot_id':'not-a-fingerprint'},{**page,'records':[{}]*21},
                    {**page,'owner_id':'private'},{**page,'next_cursor':'x'*1025}]:
            with self.assertRaises(ValidationError):validate(bad,'LearningFootprintMap')
    def test_practice_validity_is_unverified_applicability_and_never_model_supplied(self):
        record=fixture('agent-practice-question')
        for status,reason in [('current',None),('needs_recheck','content_changed')]:
            validate({**record,'validity':dict(status=status,reason=reason,method='node-content-v1')},'AgentPracticeRecord')
        for value in [dict(status='current',reason='content_changed',method='node-content-v1'),
                dict(status='needs_recheck',reason=None,method='node-content-v1'),
                dict(status='verified',reason=None,method='node-content-v1'),
                dict(status='current',reason=None,method='node-content-v1',content_proof='private')]:
            with self.assertRaises(ValidationError):validate(value,'PracticeValidity')
        proposal=dict(stage='question',question='题面',coverage=['知识点'],validity=dict(status='current',reason=None,method='node-content-v1'))
        with self.assertRaises(ValidationError):validate(proposal,'AgentPracticeProposal')
    def test_item_feedback_keeps_server_bound_coverage_and_unverified_status(self):
        part=dict(item_id='a',feedback='先核对长度。',outcome='needs_work',misconception='混淆索引',next_step='换一个列表。')
        validate(part,'AgentPracticeItemFeedbackProposal')
        saved={**part,'coverage':['长度'],'evidence_status':'unverified'};validate(saved,'AgentPracticeItemFeedback')
        for bad in [{**saved,'evidence_status':'verified'},{**saved,'coverage':[]},{**part,'score':100}]:
            with self.assertRaises(ValidationError):validate(bad,'AgentPracticeItemFeedback')
        with self.assertRaises(ValidationError):validate(dict(stage='question',question='题目',coverage=['长度'],item_feedback=[part]),'AgentPracticeProposal')
        for version in ('bound-feedback-spacing-v1','bound-feedback-spacing-v2'):
            validate(dict(method_version=version,evaluated_at='2026-10-13T00:00:00Z',items=[]),'PracticeReviewPlan')
    def test_typed_practice_forms_options_and_answers_are_bounded_without_keys(self):
        choice=dict(item_id='p',kind='single_choice',prompt='选一项',options=[dict(option_id='a',text='甲'),dict(option_id='b',text='乙')])
        validate(choice,'AgentPracticeItem')
        for kind in ('boolean','text'):validate(dict(item_id='p',kind=kind,prompt='题面'),'AgentPracticeItem')
        validate(dict(item_id='p',answer=False),'AgentPracticeResponse')
        for bad in [{**choice,'correct_answer':'a'},{**choice,'options':choice['options'][:1]},
                    dict(item_id='p',kind='boolean',prompt='题面',options=choice['options'])]:
            with self.assertRaises(ValidationError):validate(bad,'AgentPracticeItem')
        for response in [dict(item_id='p',answer=[]),dict(item_id='p',answer=['a','a']),dict(item_id='p',answer=1)]:
            with self.assertRaises(ValidationError):validate(response,'AgentPracticeResponse')
        with self.assertRaises(ValidationError):validate(dict(stage='question',question_id=None,help_used=False,responses=[dict(item_id='p',answer=True)]),'AgentPracticeTurn')

    def test_review_advice_cannot_claim_verified_mastery_or_carry_raw_answers(self):
        item=dict(node_id='n',record_id='r',question_id='q',conversation_id='c',coverage=['列表'],
            mode='repair',reason='先练这一处。',due_at='2026-10-13T00:00:00Z',due=True,
            interval_days=0,successful_days=0,evidence_status='unverified')
        plan=dict(method_version='bound-feedback-spacing-v1',evaluated_at='2026-10-13T00:00:00Z',items=[item])
        validate(plan,'PracticeReviewPlan')
        workspace=fixture('learning-workspace');validate({**workspace,'review_plan':plan},'LearningWorkspace')
        for change in ({'evidence_status':'verified'},{'answer':'private raw answer'},{'interval_days':100}):
            with self.subTest(change=change),self.assertRaises(ValidationError):
                validate({**plan,'items':[{**item,**change}]},'PracticeReviewPlan')

    def test_dedicated_practice_request_is_optional_but_binding_is_required(self):
        body=fixture('agent-message-request');validate(body,'AgentMessageRequest')
        body['practice_turn']=dict(stage='question',question_id=None,help_used=False)
        validate(body,'AgentMessageRequest')
        body['practice_turn']=dict(stage='feedback',question_id='owned-question',help_used=True)
        validate(body,'AgentMessageRequest')
        for turn in [dict(stage='feedback',question_id=None,help_used=False),dict(stage='question',question_id='q',help_used=False),
                     dict(stage='question',question_id=None,help_used=True),dict(stage='feedback',question_id='q',help_used=False,tool='edit_graph')]:
            with self.assertRaises(ValidationError):validate({**body,'practice_turn':turn},'AgentMessageRequest')
    def test_resource_projection_keeps_private_proof_and_unbounded_body_out(self):
        value=fixture('agent-node-resource');validate(value,'AgentNodeResource')
        for change in ({'_resource_basis':{'owner_id':'private'}},{'validity':{'status':'verified','reason':None}},
                       {'document':{'excerpt':'x'*4001,'sha256':'a'*64,'truncated':True}}):
            with self.subTest(change=change),self.assertRaises(ValidationError):validate({**value,**change},'AgentNodeResource')

    def test_project_activity_is_explicit_and_model_cannot_invent_record_metadata(self):
        validate(dict(stage='question',question_id=None,help_used=False,activity='project'),'AgentPracticeTurn')
        with self.assertRaises(ValidationError):validate(dict(stage='question',question_id=None,help_used=False,activity='execute_code'),'AgentPracticeTurn')
        with self.assertRaises(ValidationError):validate(dict(stage='question',question='task',coverage=['list'],activity='project'),'AgentPracticeProposal')

    def test_capacity_chain_is_valid_but_cycle_and_overflow_are_rejected(self):
        graph=fixture('normal-graph');template=copy.deepcopy(graph['nodes'][0])
        graph['nodes']=[dict(copy.deepcopy(template),node_id=f'chain-{i}') for i in range(1000)]
        edge=copy.deepcopy(graph['edges'][0]);edge.update(relation='composition',requirement='required',prerequisite_group=None)
        graph['edges']=[dict(copy.deepcopy(edge),edge_id=f'edge-{i}',source_id=f'chain-{i}',target_id=f'chain-{i+1}') for i in range(999)]
        validate_graph(graph)
        graph['edges'].append(dict(copy.deepcopy(edge),edge_id='cycle',source_id='chain-999',target_id='chain-0'))
        with self.assertRaises(ValueError):validate_graph(graph)
        graph['edges'].pop();graph['nodes'].append(dict(copy.deepcopy(template),node_id='overflow'))
        with self.assertRaises(ValidationError):validate_graph(graph)

    def test_zero_version_requires_working_marker_and_reasoning_is_an_optional_bounded_field(self):
        graph=fixture('normal-graph');graph['graph_version']=0
        with self.assertRaises(ValidationError):validate_graph(graph)
        graph['working_patch_id']='owned-working-patch';validate_graph(graph)
        trace=fixture('execution-trace');trace['steps'][0]['reasoning_text']='External provider reasoning';validate(trace,'ExecutionTrace')
        memory=fixture('agent-memory')
        with self.assertRaises(ValidationError):validate({**memory,'evidence_status':'verified'},'AgentMemory')

    def test_agent_ability_is_raw_unverified_and_cannot_grant_mastery(self):
        observation=dict(observation_id='83dcbd51-cfc3-40d3-ac37-515a30a57d48',goal_id='7b41f9f4-5c16-42e0-ab29-6508ff124c6b',created_at='2026-10-10T00:00:00Z',quote='循环还不太会',coverage=['循环'],status='needs_help',evidence_status='unverified')
        validate(observation,'AgentAbilityObservation')
        for changes in ({'status':'mastered'},{'evidence_status':'verified'},{'assessment':{'passed':True}}):
            with self.assertRaises(ValidationError):validate({**observation,**changes},'AgentAbilityObservation')
        workspace=fixture('learning-workspace');workspace['agent_abilities']=[observation];validate(workspace,'LearningWorkspace')

    def test_learning_workspace_decision_basis_and_stale_reasons_are_backward_compatible(self):
        workspace=fixture('learning-workspace')
        self.assertRegex(workspace['decision_basis_id'],r'^db-[a-f0-9]{64}$')
        self.assertFalse(workspace['agent_plan_stale'])
        validate(workspace,'LearningWorkspace')
        validate({k:v for k,v in workspace.items() if k not in
                  ('decision_basis_id','agent_plan_stale','agent_plan_stale_reasons')},'LearningWorkspace')
        with self.assertRaises(ValidationError):
            validate({**workspace,'decision_basis_id':'client-asserted'},'LearningWorkspace')
        advice=dict(goal_id=workspace['goal_id'],goal_version=workspace['goal_version'],
            graph_version=workspace['graph_version'],history_cutoff=workspace['history_cutoff'],
            summary='建议',states=[],actions=[],resources=[],unmapped_event_ids=[],warnings=[],
            decision_basis_id=workspace['decision_basis_id'])
        validate(advice,'LearningAdvice')

    def test_execution_facts_accept_bounded_iterations_and_reject_private_reasoning(self):
        trace=fixture('execution-trace');validate(trace,'ExecutionTrace')
        with self.assertRaises(ValidationError):validate({**trace,'reasoning_content':'private'},'ExecutionTrace')
        with self.assertRaises(ValidationError):validate({**trace,'model_calls':14},'ExecutionTrace')
        validate({**trace,'model_calls':13,'max_model_calls':13,'steps':[{**trace['steps'][0],'attempt':8}]},'ExecutionTrace')
        with self.assertRaises(ValidationError):validate({**trace,'steps':[{**trace['steps'][0],'attempt':9}]},'ExecutionTrace')
        with self.assertRaises(ValidationError):validate({**trace,'steps':[{**trace['steps'][0],'codes':['raw-private-message']}]},'ExecutionTrace')
        response=fixture('ai-chat-response');response['usage']['model_calls']=5;validate(response,'AIChatResponse')
    def test_native_search_response_preserves_legacy_basic_and_counts_paid_search(self):
        validate(fixture('ai-chat-response'),'AIChatResponse')
        native=fixture('ai-chat-native-search');validate(native,'AIChatResponse')
        self.assertIsNone(native['usage']['search_credits'])
        trace=fixture('execution-trace');trace.update(model_calls=8,max_model_calls=8)
        trace['steps']=[dict(stage='search',attempt=1,status='passed',codes=[])]
        validate(trace,'ExecutionTrace')
        with self.assertRaises(ValidationError):validate({**native,'search_provider':'invented'},'AIChatResponse')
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
    def test_practice_export_version_and_privacy_are_enforced(self):
        export=fixture('account-goal-export')
        practice=fixture('rule-practice-answered')
        value={**export,'export_version':'1.1','rule_practices':[practice]}
        validate(value,'AccountGoalExport')
        for mutation in ({**value,'export_version':'1.0'},
                         {**value,'learning_records_included':False,'learner_events':[]}):
            with self.subTest(version=mutation['export_version']),self.assertRaises(ValidationError):
                validate(mutation,'AccountGoalExport')
        validate({**value,'learning_records_included':False,'learner_events':[],'rule_practices':[]},'AccountGoalExport')

    def test_learning_history_ai_records_privacy_and_private_fields(self):
        value=fixture('learning-history-ai')
        validate(value,'LearningHistory')
        legacy={k:v for k,v in value.items() if k!='agent_practices'}
        validate(legacy,'LearningHistory')
        validate({**value,'records_included':False,'agent_practices':[]},'LearningHistory')
        for kind in ('privacy','basis','trace','independence'):
            invalid=copy.deepcopy(value)
            if kind=='privacy':invalid['records_included']=False
            if kind=='basis':invalid['agent_practices'][0]['content_proof']={'private':'not allowed'}
            if kind=='trace':invalid['agent_practices'][0]['practice']['reasoning_text']='private'
            if kind=='independence':invalid['agent_practices'][0]['practice']['independence']='independent'
            with self.subTest(kind=kind),self.assertRaises(ValidationError):
                validate(invalid,'LearningHistory')

    def test_autonomous_agent_fields_are_optional_and_typed(self):
        conversation=fixture('agent-conversation')
        validate({**conversation,'autonomous':True},'AgentConversation')
        request=fixture('agent-message-request')
        validate({**request,'autonomous':True},'AgentMessageRequest')
        plan=fixture('agent-plan')
        validate({**plan,'action':{**plan['action'],'current_level_quote':'完全零基础'}},'AgentPlan')
        for value,definition in (({**request,'autonomous':'true'},'AgentMessageRequest'),
                                 ({**plan,'action':{**plan['action'],'current_level_quote':''}},'AgentPlan')):
            with self.subTest(definition=definition),self.assertRaises(ValidationError):validate(value,definition)

    def test_api_paths_resolve_against_one_server_prefix(self):
        api=json.loads((ROOT/'packages/contracts/api/openapi.json').read_text(encoding='utf-8'))
        self.assertTrue(api['servers'][0]['url'].endswith('/api/v1'))
        self.assertTrue(all(not path.startswith('/api/v1/') for path in api['paths']))
        for suffix in ('record-learning','dismiss'):
            path='/agent-conversations/{conversation_id}/actions/{action_id}/'+suffix
            self.assertIn(path,api['paths'])
    def test_agent_learning_and_practice_are_typed_without_verified_grading(self):
        plan=fixture('agent-learning-plan')
        validate(plan,'AgentLearningPlan')
        question=fixture('agent-practice-question');validate(question,'AgentPracticeRecord')
        for value,definition in (({**question,'independence':'independent'},'AgentPracticeRecord'),
                                 ({**question,'grading_mode':'verified'},'AgentPracticeRecord'),
                                 ({**plan,'evidence_status':'mastered'},'AgentLearningPlan')):
            with self.subTest(definition=definition),self.assertRaises(ValidationError):validate(value,definition)
if __name__=='__main__':unittest.main()

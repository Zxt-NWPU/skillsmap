"""Synthetic constraint repairs and tool-feedback loops. Never use real keys."""
from copy import deepcopy
from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import MagicMock
from urllib.error import HTTPError

from skillsmap.core.config import Settings
from skillsmap.core.contracts import validate
from skillsmap.core.errors import ApiFailure
from skillsmap.integrations.ai_provider import AIRuntime, GLMGraphProvider, AIRequestCancelled
from skillsmap.integrations.algorithm_adapter import create_adapter
from skillsmap.integrations.model_runtime import ContractJSONProvider
from skillsmap.integrations.execution_trace import ExecutionTrace
from skillsmap.integrations.agent_planner import plan_with_tools
from test_ai_integration import Transport, completion
from test_member_b_adapter import payload, node


class AgentReasoningTests(unittest.TestCase):
    def test_invalid_local_revision_snapshot_is_rejected_before_provider_call(self):
        class Provider:
            full_graph_revision=True
            method_version='synthetic-invalid-base'
            calls=0
            def propose(self,context):self.calls+=1
        provider=Provider();wrapped=ContractJSONProvider(provider)
        request=self.request();request['current_graph']={'graph_version':0,'nodes':[],'edges':[]}
        with self.assertRaises(ApiFailure) as raised:wrapped.propose(request)
        self.assertEqual(raised.exception.code,'INVALID_GRAPH');self.assertEqual(provider.calls,0)

    def test_each_returned_reasoning_round_and_long_text_are_preserved(self):
        first=self.plan('answer');second=self.plan('answer')
        responses=[completion(json.dumps(v)) for v in (first,second)]
        for response,text in zip(responses,['第一轮真实返回的推理','第二轮真实返回的复查']):
            response['choices'][0]['message']['reasoning_content']=text
        transport=Transport(*responses);runtime=AIRuntime(self.settings,opener=transport);trace=ExecutionTrace(4)
        with runtime.operation(model_calls=4,search_calls=0) as budget:
            plan_with_tools(runtime,self.snapshot(),{},'test',lambda name:{},trace,budget)
        self.assertEqual([s.get('reasoning_text') for s in trace.steps],['第一轮真实返回的推理','第二轮真实返回的复查'])
        trace.reasoning('x'*65537)
        self.assertEqual(len(trace.steps[-1]['reasoning_text']),65537)
        self.assertFalse(trace.steps[-1]['reasoning_truncated'])
        validate(trace.public(2),'ExecutionTrace')

    def test_full_graph_revision_of_zero_version_working_map_passes_and_keeps_stable_ids(self):
        request=self.request();root=node();root['evidence_refs']=[]
        graph=dict(goal_id=request['goal']['goal_id'],goal_version=request['goal']['goal_version'],graph_version=0,
            working_patch_id='working-root',nodes=[root],edges=[],sources=[],warnings=[],content_status='source_missing')
        validate(graph,'SkillGraph')
        child=deepcopy(root);child.update(node_id='validation',title='输入校验',kind='topic');child['scope']['coverage']=['输入校验']
        edge=dict(edge_id='composition',source_id=root['node_id'],target_id=child['node_id'],relation='composition',requirement='required',prerequisite_group=None,evidence_refs=[])
        result=dict(nodes=[root,child],edges=[edge],sources=[],warnings=[],claim_checks=[],reason='按目标补充',is_test_fixture=False)
        class Provider:
            full_graph_revision=True
            requires_self_review=True
            method_version='synthetic-full-graph'
            def propose(self,context):return deepcopy(result)
        wrapped=ContractJSONProvider(Provider(),max_attempts=4)
        request.update(kind='expand',node_id=root['node_id'],current_graph=graph)
        operations=wrapped.propose(request)['operations']
        self.assertEqual([op['op'] for op in operations],['add_node','add_edge'])
        self.assertEqual(operations[0]['value']['node_id'],'validation')
        self.assertEqual([s['stage'] for s in wrapped.trace.steps],['generation','review'])
        self.assertEqual([s['status'] for s in wrapped.trace.steps],['passed','passed'])

    def setUp(self):
        from unittest.mock import patch
        legacy=patch('skillsmap.integrations.ai_provider.GLMGraphProvider.incremental_output',False)
        legacy.start();self.addCleanup(legacy.stop)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.settings = Settings("sqlite://", run_worker=False, ai_enabled=True, graph_max_attempts=4, agent_max_rounds=4,
            ai_provider="deepseek", deepseek_api_key="synthetic-only", deepseek_allow_calls=True,
            ai_budget_path=str(Path(self.temp.name) / "budget.sqlite"))

    def test_unsupported_ui_preference_quote_gets_specific_repair_without_losing_goal_memory(self):
        message = '我想学Python列表，用来合并两份名字名单。先聊聊，不要开始生成地图。'
        snapshot = self.snapshot();snapshot['body']['message'] = message
        goal_memory = dict(content='想学习Python列表以合并两份名字名单', kind='goal',
            tags=['Python', '列表'], quotes=['我想学Python列表，用来合并两份名字名单'])
        unsupported = dict(content='喜欢直觉和类比讲解', kind='preference',
            tags=['讲解偏好'], quotes=['用直觉和类比'])
        first = self.plan('answer');first['action']['memories'] = [goal_memory, unsupported]
        corrected = deepcopy(first);corrected['action']['memories'] = [goal_memory]
        result, calls, trace, transport = self.run_planner([first, corrected], snapshot=snapshot)
        self.assertEqual(calls, 2)
        self.assertEqual(result['action']['memories'], [goal_memory])
        feedback = json.loads(transport.requests[1][1]['messages'][-1]['content'])['preflight']
        self.assertEqual(feedback['issues'], ['learning_scope'])
        self.assertEqual(feedback['details'][0]['path'], 'action.memories.1.quotes.0')
        self.assertEqual(feedback['details'][0]['actual'], '用直觉和类比')
        self.assertIn('UI defaults', feedback['details'][0]['requirement'])
        self.assertEqual([s['status'] for s in trace.steps], ['failed', 'passed'])

    def test_schema_repair_feedback_names_the_invalid_action_field(self):
        malformed = self.plan('answer');malformed['action']['target_graph_version'] = 'invented'
        valid = self.plan('answer')
        _, calls, _, transport = self.run_planner([malformed, valid, valid])
        self.assertEqual(calls, 3)
        feedback = json.loads(transport.requests[1][1]['messages'][-1]['content'])['schema_feedback']
        self.assertEqual(feedback['path'], 'action.target_graph_version')
        self.assertIn('integer', feedback['requirement'])

    def request(self):
        value = payload()
        value["goal"]["spec"]["boundary"]["included_topics"].append("输入校验")
        return dict(goal=value["goal"], current_graph=None, materials=[])

    def test_source_ids_compile_authoritative_metadata_before_full_checks_and_self_review(self):
        from test_member_b_adapter import materials
        request = self.request();request['materials'] = materials(None)
        _, result = self.drafts()
        result['nodes'][0]['evidence_refs'] = ['synthetic-source']
        result['source_ids'] = ['synthetic-source']
        class Provider:
            source_id_output = True
            requires_self_review = True
            method_version = 'synthetic-source-id'
            def __init__(self):self.requests = []
            def generate(self, context):self.requests.append(deepcopy(context));return deepcopy(result)
        provider = Provider();wrapped = ContractJSONProvider(provider, max_attempts=4)
        original = deepcopy(request)
        actual = wrapped.generate(request)
        self.assertEqual(actual['sources'], [request['materials'][0]['source_ref']])
        self.assertNotIn('source_ids', actual)
        self.assertEqual(wrapped.generation_problems(actual, request), [])
        self.assertEqual(len(provider.requests), 2)
        self.assertTrue(provider.requests[1]['self_review'])
        self.assertEqual(provider.requests[0]['source_catalog']['synthetic-source'], actual['sources'][0])
        output_schema=provider.requests[0]['output_schema']
        self.assertIn('source_ids',output_schema['required'])
        self.assertNotIn('sources',output_schema['properties'])
        self.assertEqual(provider.requests[1]['previous_draft']['source_ids'],['synthetic-source'])
        self.assertNotIn('sources',provider.requests[1]['previous_draft'])
        self.assertEqual(request, original)
        self.assertIn('source_ids', result)

    def test_source_ids_reject_unknown_duplicate_and_conflicting_metadata(self):
        from test_member_b_adapter import materials
        request = self.request();request['materials'] = materials(None)
        _, result = self.drafts()
        for ids in (['invented-source'], ['synthetic-source'] * 2, 'synthetic-source', [None]):
            with self.subTest(ids=ids):
                value = dict(result, source_ids=ids)
                original = deepcopy(value)
                _, problems = ContractJSONProvider.materialize_sources(value, request)
                self.assertTrue(problems)
                self.assertEqual(value, original)
        conflicting = dict(result, source_ids=['synthetic-source'], sources=[dict(request['materials'][0]['source_ref'], url='https://example.test/invented')])
        _, problems = ContractJSONProvider.materialize_sources(conflicting, request)
        self.assertTrue(problems)
        self.assertEqual(conflicting['sources'][0]['url'], 'https://example.test/invented')

    def test_unknown_source_id_gets_bounded_feedback_then_valid_source_passes(self):
        from test_member_b_adapter import materials
        request = self.request();request['materials'] = materials(None)
        _, result = self.drafts()
        wrapped = self.wrapper([dict(result, source_ids=['unknown']), dict(result, source_ids=['synthetic-source'])])
        actual = wrapped.generate(request)
        self.assertEqual(actual['sources'], [request['materials'][0]['source_ref']])
        feedback = wrapped.provider.generate.call_args.args[0]['correction_required']
        self.assertIn('synthetic-source', feedback[0])
        self.assertEqual([s['status'] for s in wrapped.trace.steps], ['failed', 'passed'])

    def test_full_graph_revision_can_reference_existing_source_id_without_recopied_metadata(self):
        from test_member_b_adapter import materials
        request = self.request();_, result = self.drafts()
        result.update(source_ids=['synthetic-source'], reason='完善说明', warnings=[], claim_checks=[], is_test_fixture=False)
        source = materials(None)[0]['source_ref']
        graph = dict(goal_id=request['goal']['goal_id'], goal_version=request['goal']['goal_version'], graph_version=1,
            nodes=deepcopy(result['nodes']), edges=[], sources=[source], warnings=[], content_status='sourced')
        result['nodes'][0]['description'] = '更新后的说明'
        class Provider:
            source_id_output = True
            full_graph_revision = True
            requires_self_review = True
            method_version = 'synthetic-source-revision'
            def propose(self, context):return deepcopy(result)
        request.update(current_graph=graph, kind='expand', node_id=graph['nodes'][0]['node_id'], base_graph_version=1, source_versions=[])
        original = deepcopy(request)
        wrapped = ContractJSONProvider(Provider(), max_attempts=4)
        actual = wrapped.propose(request)
        self.assertEqual(actual['operations'][0]['op'], 'update_node')
        self.assertNotIn('source_ids', actual)
        self.assertEqual(actual['sources'], [])  # Existing sources stay in the base graph.
        self.assertEqual(request, original)
        self.assertEqual([s['stage'] for s in wrapped.trace.steps], ['generation', 'review'])

    def drafts(self):
        root = node();root["evidence_refs"] = []
        bad = dict(nodes=[root], edges=[])
        topic = deepcopy(root);topic.update(node_id="validation",title="输入校验",kind="topic")
        topic["scope"]["coverage"] = ["输入校验"]
        good = dict(nodes=[root,topic],edges=[])
        return bad,good

    def wrapper(self, drafts, limit=4):
        provider = MagicMock(method_version="synthetic")
        provider.generate.side_effect = drafts
        return ContractJSONProvider(provider, max_attempts=limit)

    def test_schema_valid_but_uncovered_goal_is_repaired_by_full_validator(self):
        bad,good = self.drafts()
        validate(good["nodes"][1],"SkillNode")
        wrapped=self.wrapper([bad,good]);request=self.request();snapshot=deepcopy(request)
        self.assertEqual(wrapped.shape_problems(bad,request), [])
        self.assertTrue(wrapped.generation_problems(bad,request))
        self.assertEqual(wrapped.generate(request),good)
        self.assertEqual(wrapped.provider.generate.call_count,2)
        feedback=wrapped.provider.generate.call_args.args[0]["correction_required"]
        self.assertTrue(any("输入校验" in issue for issue in feedback))
        self.assertEqual(request,snapshot)
        self.assertEqual(wrapped.trace.steps[0]["codes"],["coverage"])
        self.assertEqual(wrapped.trace.steps[-1]["status"],"passed")

    def test_title_mismatch_exclusion_and_composition_cycle_are_checked(self):
        _,good=self.drafts();request=self.request()
        for problem in ("title","exclusion","cycle"):
            value=deepcopy(good)
            if problem=="title":value["nodes"][0]["title"]="错误目标"
            elif problem=="exclusion":value["nodes"][1]["description"]="在线支付"
            else:
                value["edges"]=[dict(edge_id=str(i),source_id=a,target_id=b,relation="composition",requirement="required",prerequisite_group=None,evidence_refs=[]) for i,(a,b) in enumerate([("goal-node","validation"),("validation","goal-node")])]
            with self.subTest(problem=problem):
                self.assertEqual(ContractJSONProvider.shape_problems(value,request),[])
                self.assertTrue(ContractJSONProvider.generation_problems(value,request))

    def test_four_repairs_exhaust_without_publishing_or_raw_diagnostics(self):
        bad,_=self.drafts();bad["nodes"][0]["description"]="synthetic-private-draft"
        wrapped=self.wrapper([bad]*4)
        from skillsmap_algorithms.graph_generation.provider import ModelOutputError
        with self.assertRaises(ModelOutputError):wrapped.generate(self.request())
        self.assertEqual(wrapped.provider.generate.call_count,4)
        self.assertEqual(wrapped.last_failure.code,"INVALID_GRAPH")
        self.assertNotIn("synthetic-private",json.dumps(wrapped.trace.public()))
        validate(wrapped.trace.public(4),"ExecutionTrace")

    def test_valid_first_draft_returns_early_pending_review(self):
        _,good=self.drafts();wrapped=self.wrapper([good])
        wrapped.generate(self.request());self.assertEqual(wrapped.provider.generate.call_count,1)
        from skillsmap_algorithms.graph_generation.api import generate_candidate
        candidate=generate_candidate({**self.request(),"graph":None},provider=lambda _:good)
        self.assertEqual(candidate["validation"]["semantic"],"pending")

    def test_json_output_is_repaired_but_network_and_rate_limit_never_retry(self):
        _,good=self.drafts()
        for first,expected in ((completion("not json"),3),({"unexpected_envelope":True},1),(HTTPError("synthetic",429,"private",{},None),1),(TimeoutError(),1)):
            with self.subTest(first=type(first).__name__):
                transport=Transport(first,completion(json.dumps(good)),completion(json.dumps(good)))
                wrapped=ContractJSONProvider(GLMGraphProvider(AIRuntime(self.settings,opener=transport)),max_attempts=4)
                try:wrapped.generate(self.request())
                except ApiFailure:self.assertEqual(expected,1)
                self.assertEqual(len(transport.requests),expected)

    def test_cancel_between_invalid_draft_and_repair_stops_next_call(self):
        from threading import Event
        stop=Event();bad,_=self.drafts();wrapped=self.wrapper([bad]);wrapped.cancelled=stop
        wrapped.trace.on_step=lambda execution:stop.set() if execution["steps"][-1]["status"]=="failed" else None
        with self.assertRaises(AIRequestCancelled):wrapped.generate(self.request())
        self.assertEqual(wrapped.provider.generate.call_count,1)

    def snapshot(self):
        return dict(goal=payload()["goal"],graph=None,node=None,available_graph_versions=[],body={"message":"生成技能树"})

    def plan(self,kind="generate_map",**fields):
        return dict(answer="准备候选，请审查。",action=dict(kind=kind,instruction="生成技能树",target_graph_version=None,**fields))

    def run_planner(self, values, snapshot=None, tool=None):
        transport=Transport(*[completion(json.dumps(value)) for value in values])
        runtime=AIRuntime(self.settings,opener=transport);trace=ExecutionTrace(self.settings.agent_max_rounds+2)
        with runtime.operation(model_calls=trace.limit,search_calls=0) as budget:
            plan,calls=plan_with_tools(runtime,snapshot or self.snapshot(),{},"合成指令",tool or (lambda name:{"source":"synthetic-state"}),trace,budget)
        return plan,calls,trace,transport

    def test_read_only_tool_observation_precedes_plan_and_action_review(self):
        inspected=[]
        plan,calls,trace,transport=self.run_planner([{"tool":"read_goal"},self.plan(),self.plan()],tool=lambda name:inspected.append(name) or {"goal":"current"})
        self.assertEqual(inspected,["read_goal"]);self.assertEqual(calls,3)
        self.assertEqual(plan["action"]["kind"],"generate_map")
        self.assertIn("tool_result",transport.requests[1][1]["messages"][-1]["content"])
        self.assertIn("preflight",transport.requests[2][1]["messages"][-1]["content"])
        self.assertTrue(any(s["stage"]=="review" for s in trace.steps))

    def test_nested_answer_is_text_only_and_outer_action_still_requires_review(self):
        value=self.plan('answer')
        value['answer']=json.dumps({'answer':'八神的练习\n\n先稳定输入','action':{'kind':'edit_graph'}})
        plan,calls,trace,transport=self.run_planner([value,value])
        self.assertEqual(plan['answer'],'八神的练习\n\n先稳定输入')
        self.assertEqual(plan['action']['kind'],'answer')
        self.assertEqual(calls,2)
        self.assertEqual(trace.steps[-1]['stage'],'review')
        self.assertEqual(json.loads(transport.requests[1][1]['messages'][-3]['content'])['answer'],plan['answer'])

    def test_incomplete_answer_envelope_gets_schema_feedback_and_then_review(self):
        value=self.plan('answer');value['answer']='{"answer":"未结束'
        plan,calls,trace,transport=self.run_planner([value,self.plan('answer'),self.plan('answer')])
        self.assertEqual(calls,3)
        self.assertIn('schema_feedback',transport.requests[1][1]['messages'][-1]['content'])
        self.assertEqual(trace.steps[-1]['stage'],'review')

    def test_completed_empty_response_gets_one_feedback_round_then_review(self):
        transport=Transport(completion(''),completion(json.dumps(self.plan('answer'))),completion(json.dumps(self.plan('answer'))))
        runtime=AIRuntime(self.settings,opener=transport);trace=ExecutionTrace(self.settings.agent_max_rounds+2)
        with runtime.operation(model_calls=trace.limit,search_calls=0) as budget:
            plan,calls=plan_with_tools(runtime,self.snapshot(),{},'合成指令',lambda name:{},trace,budget)
        self.assertEqual(calls,3);self.assertEqual(len(transport.requests),3)
        self.assertEqual(plan['action']['kind'],'answer')
        self.assertIn('response_feedback',transport.requests[1][1]['messages'][-1]['content'])
        self.assertEqual(trace.steps[-1]['stage'],'review')

    def test_repeated_empty_response_stops_without_loop_or_commit(self):
        transport=Transport(completion(''),completion(''),completion(json.dumps(self.plan('answer'))))
        runtime=AIRuntime(self.settings,opener=transport);trace=ExecutionTrace(self.settings.agent_max_rounds+2)
        with runtime.operation(model_calls=trace.limit,search_calls=0) as budget:
            with self.assertRaises(ApiFailure):plan_with_tools(runtime,self.snapshot(),{},'合成指令',lambda name:{},trace,budget)
        self.assertEqual(len(transport.requests),2)

    def test_empty_repair_after_distinct_tool_observation_still_requires_review(self):
        values=['',{'tool':'read_goal'},'',{'tool':'read_graph'},self.plan('answer'),self.plan('answer')]
        transport=Transport(*[completion(json.dumps(v) if v else '') for v in values])
        runtime=AIRuntime(self.settings,opener=transport);trace=ExecutionTrace(self.settings.agent_max_rounds+2)
        inspected=[]
        with runtime.operation(model_calls=trace.limit,search_calls=0) as budget:
            plan,calls=plan_with_tools(runtime,self.snapshot(),{},'合成指令',lambda name:inspected.append(name) or {},trace,budget)
        self.assertEqual(inspected,['read_goal','read_graph'])
        self.assertEqual(calls,6);self.assertEqual(len(transport.requests),6)
        self.assertEqual(trace.steps[-1]['stage'],'review')
        self.assertEqual(plan['action']['kind'],'answer')

    def test_duplicate_tool_does_not_enable_another_empty_repair(self):
        values=['',{'tool':'read_goal'},'',{'tool':'read_goal'},'']
        transport=Transport(*[completion(json.dumps(v) if v else '') for v in values])
        runtime=AIRuntime(self.settings,opener=transport);trace=ExecutionTrace(self.settings.agent_max_rounds+2)
        inspected=[]
        with runtime.operation(model_calls=trace.limit,search_calls=0) as budget:
            with self.assertRaises(ApiFailure):
                plan_with_tools(runtime,self.snapshot(),{},'合成指令',lambda name:inspected.append(name) or {},trace,budget)
        self.assertEqual(inspected,['read_goal']);self.assertEqual(len(transport.requests),5)

    def test_distinct_observations_still_have_three_empty_repairs_total(self):
        from dataclasses import replace
        values=['',{'tool':'read_goal'},'',{'tool':'read_graph'},'',{'tool':'read_memories'},'']
        transport=Transport(*[completion(json.dumps(v) if v else '') for v in values])
        runtime=AIRuntime(replace(self.settings,agent_max_rounds=6),opener=transport);trace=ExecutionTrace(8)
        with runtime.operation(model_calls=8,search_calls=0) as budget:
            with self.assertRaises(ApiFailure):
                plan_with_tools(runtime,self.snapshot(),{},'合成指令',lambda name:{},trace,budget)
        self.assertEqual(len(transport.requests),7)

    def test_missing_node_and_learning_scope_are_fed_back_before_dispatch(self):
        for kind,code in (("expand_node","no_node"),("learning_report","learning_scope")):
            snapshot=self.snapshot()
            if kind=="learning_report":snapshot["body"]["message"]="我只学会len"
            with self.subTest(kind=kind):
                plan,calls,trace,_=self.run_planner([self.plan(kind),self.plan("answer")],snapshot)
                self.assertEqual(plan["action"]["kind"],"answer");self.assertEqual(calls,2)
                self.assertIn(code,trace.steps[0]["codes"])

    def test_unknown_executable_tool_exhausts_budget_without_execution(self):
        invoked=[]
        with self.assertRaises(ApiFailure):self.run_planner([{"tool":"run_shell"}]*6,tool=lambda name:invoked.append(name))
        self.assertEqual(invoked,[])

    def test_tool_rounds_leave_two_distinct_calls_for_answer_and_review(self):
        tools=['read_goal','read_graph','learning_context','read_memories'];invoked=[]
        values=[{'tool':name} for name in tools]+[self.plan('answer'),self.plan('answer')]
        plan,calls,trace,transport=self.run_planner(values,tool=lambda name:invoked.append(name) or {})
        self.assertEqual(invoked,tools);self.assertEqual(calls,6)
        self.assertEqual(plan['action']['kind'],'answer')
        self.assertEqual(trace.steps[-1]['stage'],'review')
        self.assertIn('本轮工具观察已经结束',transport.requests[4][1]['messages'][-1]['content'])

    def test_reserved_finish_rounds_do_not_open_more_tools_or_skip_review(self):
        invoked=[];tools=['read_goal','read_graph','learning_context','read_memories']
        values=[{'tool':name} for name in tools]+[{'tool':'search_history','query':'more'},self.plan('answer')]
        with self.assertRaises(ApiFailure):self.run_planner(values,tool=lambda name:invoked.append(name) or {})
        self.assertEqual(invoked,tools)

    def test_live_agent_rollback_uses_current_quote_and_real_history(self):
        from skillsmap.integrations.agent_planner import preflight
        snapshot=self.snapshot();snapshot.update(autonomous=True,mode='live',available_graph_versions=[1,2])
        snapshot['goal']['graph_version']=2
        snapshot['graph']={'graph_version':2,'nodes':[],'edges':[]}
        snapshot['body']['message']='撤销刚才的地图修改'
        plan=self.plan('rollback_map');plan['action'].update(target_graph_version=1,rollback_request_quote='撤销刚才的地图修改')
        self.assertEqual(preflight(plan,snapshot),[])
        plan['action']['rollback_request_quote']='历史里的授权'
        self.assertIn('authorization',preflight(plan,snapshot))
        plan['action'].update(target_graph_version=999,rollback_request_quote='撤销刚才的地图修改')
        self.assertIn('authorization',preflight(plan,snapshot))

    def test_agent_can_choose_same_goal_node_but_cannot_override_user_context(self):
        from skillsmap.integrations.agent_planner import preflight
        snapshot=self.snapshot();snapshot["graph"]={"nodes":[{"node_id":"a"},{"node_id":"b"}]}
        proposal=self.plan("expand_node",target_node_id="a")
        self.assertEqual(preflight(proposal,snapshot),[])
        snapshot["node"]={"node_id":"b"}
        self.assertIn("authorization",preflight(proposal,snapshot))
        snapshot["node"]=None;proposal["action"]["target_node_id"]="other-goal-node"
        self.assertIn("reference",preflight(proposal,snapshot))

    def test_simple_answer_is_reviewed_and_reasoning_is_separate_from_answer_and_usage(self):
        plan,calls,trace,transport=self.run_planner([self.plan("answer"),self.plan("answer")])
        self.assertEqual(calls,2);body=transport.requests[0][1]
        self.assertEqual(body["thinking"],{"type":"enabled"})
        self.assertEqual(body["reasoning_effort"],"high");self.assertNotIn("temperature",body)
        self.assertEqual(transport.requests[0][2],90)
        value=completion("安全回答");value["choices"][0]["message"]["reasoning_content"]="private-thinking"
        content,usage=AIRuntime(self.settings,opener=Transport(value)).chat([],reasoning=True)
        self.assertEqual(content,"安全回答");self.assertNotIn("private-thinking",json.dumps(usage))

    def test_reviewer_can_replace_a_structurally_valid_but_bad_answer(self):
        first=self.plan('answer');first['answer']='所有Python对象都有len'
        final=self.plan('answer');final['answer']='列表支持len，生成器不支持。'
        result,calls,trace,transport=self.run_planner([first,final])
        self.assertEqual(result['answer'],final['answer']);self.assertEqual(calls,2)
        self.assertTrue(any(s['stage']=='review' for s in trace.steps))
        self.assertEqual(transport.requests[1][1]['thinking'],{'type':'enabled'})
        self.assertTrue(any('复查角色' in m.get('content','') for m in transport.requests[1][1]['messages'] if m['role']=='system'))

    def test_configuration_is_bounded_and_live_adapter_uses_same_budget(self):
        adapter=create_adapter("member_b_live",enable_mock=False,settings=self.settings)
        self.assertEqual(adapter.generation_provider.max_attempts,4)
        self.assertEqual(adapter.generation_provider.provider.max_attempts,4)
        for change in ({"graph_max_attempts":7},{"agent_max_rounds":1},{"ai_reasoning_effort":"invalid"},{"ai_reasoning_timeout_seconds":181}):
            from dataclasses import replace
            with self.subTest(change=change),self.assertRaises(ValueError):replace(self.settings,**change)

    def test_graph_has_room_for_reasoning_and_complete_json_without_leaking_to_errors(self):
        response=completion("{}")
        response["choices"][0]["message"]["reasoning_content"]="private-thinking"
        transport=Transport(response)
        cloud=GLMGraphProvider(AIRuntime(self.settings,opener=transport))
        self.assertEqual(cloud.generate({}),{})
        body=transport.requests[0][1]
        self.assertNotIn('max_tokens',body)
        self.assertEqual(body["thinking"],{"type":"enabled"})
        self.assertNotIn("private-thinking",json.dumps(cloud.last_error))

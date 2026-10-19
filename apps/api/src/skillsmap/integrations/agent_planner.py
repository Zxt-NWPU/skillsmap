"""Bounded plan / read-only tools / preflight / review loop, without business writes."""
from copy import deepcopy
import json
import re
from skillsmap.core.contracts import validate
from skillsmap.core.errors import ApiFailure
from skillsmap.integrations.execution_trace import ExecutionTrace
from skillsmap.integrations.answer_text import answer_text, PROSE_POLICY

TOOLS = ("read_goal", "read_graph", "learning_context", "read_memories", "evidence_next_step", "read_wiki")


def preflight(plan, snapshot, *, details=None):
    action = plan["action"]
    kind = action["kind"]
    issues = []
    def explain(path, requirement, actual=None):
        if details is not None:
            item = {"path": path, "requirement": requirement}
            if actual is not None:
                item["actual"] = actual
            details.append(item)
    goal, graph = snapshot["goal"], snapshot.get("graph")
    if action.get('sprint_update') and (not goal or not snapshot.get('autonomous') or
            action['sprint_update']['request_quote'] not in snapshot['body']['message']):
        issues.append('learning_scope')
        explain('action.sprint_update','Only save explicitly requested study constraints with an exact quote from the current message; preserve unchanged settings.')
    from skillsmap.services.practice_turn import issues as practice_issues
    for issue in practice_issues(action, snapshot):
        issues.append(issue)
        explain('action.practice', 'Use unique item/option IDs and item coverage contained in question coverage.' if issue=='practice_form' else
            'Return item_feedback for every original item exactly once; overall outcome must reflect any needs_work, then inconclusive, else looks_correct.' if issue=='practice_feedback' else
            'Follow practice_turn exactly: only a practice action, matching stage/question_id, full message as answer_quote, request help_used; no other mutations.')
    from skillsmap.services.active_diagnosis import validate_final
    for path,requirement in validate_final(plan,snapshot):
        issues.append('learning_scope');explain(path,requirement)
    learner = action.get('learner_state')
    if snapshot.get('learner_state_required') and not learner:
        issues.append('schema')
        explain('action.learner_state','Return a complete learner state every turn: adapt relevant dimensions, preserve unknowns, choose a real node or null, and ask one useful natural question. Do not invent skills or practice evidence.')
    if learner:
        from skillsmap.services.learner_position import validate_proposal
        for path,requirement in validate_proposal(learner,snapshot,action):
            issues.append('learning_scope');explain(path,requirement)
    if action.get('apply_wiki_changes') and not snapshot.get('wiki_edits'):
        issues.append('schema')
        explain('action.apply_wiki_changes','Use true only after a successful edit_wiki tool result and review of the source quotes.')
    if kind == 'goal_draft' and snapshot.get('autonomous') and (action.get('ready_to_start') is True or action.get('current_level_quote')):
        from skillsmap.services.agent_goal_flow import agent_draft, complete_agent_input
        saved = snapshot.get('goal_draft') or {}
        prepared = dict(draft=saved.get('draft_spec',{}),field_state=saved.get('field_state',{}),
                        base_version=saved.get('conversation_version',0),old=saved)
        try:
            draft,_=agent_draft(prepared,action,snapshot['body']['message'])
            if action.get('ready_to_start') is True and not complete_agent_input(draft):
                issues.append('schema')
                explain('action.draft_suggestions', 'ready_to_start requires complete GoalInput, including a user-quoted current_level. Otherwise set ready_to_start=false; an unpaused named goal can still start with a root.')
        except ApiFailure as error:
            issues.append('learning_scope')
            explain('action.current_level_quote / action.draft_suggestions', error.message)
    if kind not in ("answer", "goal_draft") and not goal:
        issues.append("no_goal")
    if kind == 'edit_graph' and not snapshot.get('graph_edits'):
        issues.append('no_changes')
        explain('action.kind', 'Call edit_graph with commands first, then review the staged changes. No full graph JSON is required.')
    if kind == "generate_map" and (not goal or goal.get("status") != "confirmed" or graph):
        issues.append("version")
    needs_graph = kind in ('expand_node','rollback_map') or kind in ('next_steps','resources') and not (snapshot.get('autonomous') and snapshot.get('mode')=='live')
    if needs_graph and not graph:
        issues.append("no_graph")
    target = action.get("target_node_id") or (snapshot.get("node") or {}).get("node_id")
    if kind == "expand_node" and not target:
        issues.append("no_node")
    if target and not any(n["node_id"] == target for n in (graph or {}).get("nodes", [])):
        issues.append("reference")
    if action.get("target_node_id") and (kind not in ("expand_node", "edit_graph", "next_steps", "resources") or
            snapshot.get("node") and target != snapshot["node"]["node_id"]):
        issues.append("authorization")
    if kind == "rollback_map":
        target = action["target_graph_version"]
        if snapshot.get('autonomous') and snapshot.get('mode')=='live':
            quote=action.get('rollback_request_quote','')
            working_target=action.get('target_working_patch_id')
            target_valid = (target is None and working_target != snapshot.get('working_patch_id') and
                any(item['patch_id']==working_target for item in snapshot.get('working_history',[]))) if working_target else target in snapshot['available_graph_versions'] and target != (goal or {}).get('graph_version')
            if not quote or quote not in snapshot['body']['message'] or not target_valid:
                issues.append('authorization')
        else:
            match = re.search(r"(?:回退|恢复)(?:到)?\s*(?:v|版本|第)?\s*(\d+)", snapshot["body"]["message"], re.I)
            if not match or target != int(match.group(1)) or target not in snapshot["available_graph_versions"]:
                issues.append("authorization")
    elif action["target_graph_version"] is not None:
        issues.append("authorization")
    if action.get('target_working_patch_id') and (kind!='rollback_map' or not snapshot.get('autonomous') or snapshot.get('mode')!='live'):
        issues.append('authorization')
    if action.get('practice') and kind!='practice' or action.get('learning_plan') and kind not in ('next_steps','resources','learning_report','practice'):
        issues.append('schema')
    if action.get('supersedes_event_id'):
        quote=action.get('correction_request_quote','')
        if kind!='learning_report' or not snapshot.get('autonomous') or snapshot.get('mode')!='live' or not quote or quote not in snapshot['body']['message'] or not any(e['event_id']==action['supersedes_event_id'] for e in snapshot.get('correctable_events',[])):
            issues.append('authorization')
    from skillsmap.services.agent_workspace import validate_artifact_action
    issues.extend(validate_artifact_action(action,snapshot))
    for index, item in enumerate(action.get('ability_observations', [])):
        if item['quote'] not in snapshot['body']['message']:
            issues.append('learning_scope')
            explain(f'action.ability_observations.{index}.quote', 'Use an exact continuous quote from the current user message, or omit this observation.', item['quote'])
    if kind == "learning_report" and action["instruction"] != snapshot["body"]["message"]:
        issues.append("learning_scope")
        explain('action.instruction', 'For learning_report this must equal the entire current user message verbatim.')
    if kind == 'learning_report' and snapshot.get('autonomous') and snapshot.get('mode') == 'live' and action.get('record_learning') is not True:
        issues.append('learning_scope')
        explain('action.record_learning', 'Use true only for an actual user learning report; otherwise choose answer.')
    origins=[snapshot['body']['message'],*[m['content'] for m in snapshot.get('history',[]) if m['role']=='user'],*[q for m in snapshot.get('memories',[]) for q in m['quotes']]]
    origins += [q['text'] for e in snapshot.get('context_summary',[]) for q in e['quotes']]
    for index, memory in enumerate(action.get('memories', [])):
        for quote_index, quote in enumerate(memory['quotes']):
            if not any(quote in text for text in origins):
                issues.append('learning_scope')
                explain(f'action.memories.{index}.quotes.{quote_index}',
                    'This quote is absent from all provided user messages and memory quotes. Replace it with an exact continuous user quote supporting this memory, or omit the unsupported memory. UI defaults, assistant replies, and search results are not user statements.', quote)
        if memory.get('target_memory_id') and not any(m['memory_id']==memory['target_memory_id'] for m in snapshot.get('memories',[])):
            issues.append('authorization')
            explain(f'action.memories.{index}.target_memory_id', 'Use a memory_id from provided memories only.', memory['target_memory_id'])
    return list(dict.fromkeys(issues))


def plan_with_tools(runtime, snapshot, data, prompt, tools, trace, budget):
    """JSON tool requests work with both providers; no arbitrary executable tools.

    A completed action is checked once locally and reviewed by the model before
    dispatch. Answers also require review; invalid plans get concrete observations.
    """
    prompt += '\n推荐学习资料前检查资料与当前节点的具体内容、学习难度及用户能否使用。优先官方具体章节、原作者教程、具体课程或仓库；网页表格片段、源码、无关论文和只有关键词相似的链接不能当作推荐。标题应是人能读懂的真实标题，保留原URL，不编造翻译标题或链接。已有来源不适用时不引用它，使用read_source了解正文或换一个查询。没有合适资料就自然说明，不能为了填满卡片勉强推荐。'
    prompt += '\n最终AgentPlan的answer字段只装回答正文。'+PROSE_POLICY+'外层仍严格遵守AgentPlan和工具协议。'
    history = [{"role": "system", "content": prompt},
               {"role": "user", "content": json.dumps(data, ensure_ascii=False)}]
    calls = 0
    observations = set()
    review_required = False
    # A new tool observation changes the next completion's input. Permit one
    # empty-completion repair per observation state, with three total at most.
    # Repeated empty output on the same input still stops immediately; the
    # existing overall round/call budget and mandatory review remain unchanged.
    empty_repaired_observations = set()
    planning_limit = runtime.settings.agent_max_rounds
    # Tool observations/format repairs cannot consume the two calls needed to
    # finish the answer and check it. These calls never open more tools.
    for attempt in range(1, planning_limit + 3):
        finishing = attempt > planning_limit
        if finishing:
            history.append({'role':'system','content':'本轮工具观察已经结束。现在只用已有资料返回完整AgentPlan，保留可用具体链接；不再请求工具，不把查资料工作留给用户。缺少的资料如实说明。已经有完整方案时再次检查它并返回最终方案。'})
        stage = "review" if review_required else "planning"
        trace.record(stage, attempt, "running")
        try:
            content, _ = runtime.chat(history, json_mode=True, max_tokens=16384, reasoning=True, reasoning_observer=trace.reasoning)
        except ApiFailure as error:
            trace.record(stage, attempt, "failed", ["provider"])
            # Only a completed, empty response is repairable here. Authentication,
            # quota, network truncation and cancellation still stop immediately.
            observation_state=len(observations)
            if (getattr(error,'empty_completion',False)
                    and observation_state not in empty_repaired_observations
                    and len(empty_repaired_observations)<3 and attempt<planning_limit+2):
                empty_repaired_observations.add(observation_state)
                calls+=1
                budget.check()
                history.append({'role':'user','content':json.dumps({'response_feedback':
                    '上一轮响应已经结束，但没有最终文本。保留已有工具观察，输出完整AgentPlan；不要重复读取失败资料或宣称操作成功。'},ensure_ascii=False)})
                continue
            raise
        calls += 1
        # Stop/ASGI cancellation is checked even when the response just arrived.
        budget.check()
        try:
            value = json.loads(content)
            read_tool = isinstance(value,dict) and set(value)=={'tool'} and value['tool'] in TOOLS
            search_tool = isinstance(value,dict) and set(value)=={'tool','query'} and value['tool'] in ('web_search','read_source','search_memories','search_history','read_graph','read_wiki') and isinstance(value['query'],str) and 0<len(value['query'].strip())<=500
            edit_tool = isinstance(value,dict) and set(value)=={'tool','commands'} and value['tool'] in ('edit_graph','edit_wiki')
            diagnosis_tool = isinstance(value,dict) and set(value)=={'tool','candidates'} and value['tool']=='plan_diagnosis'
            impact_tool = isinstance(value,dict) and set(value)=={'tool','node_ids'} and value['tool']=='inspect_impact'
            if not (read_tool or search_tool or edit_tool or diagnosis_tool or impact_tool):
                validate(value, "AgentPlan")
                value = {**value, 'answer': answer_text(value['answer'])}
        except (ValueError, TypeError, ApiFailure) as error:
            trace.record(stage, attempt, "failed", ["schema"])
            cause = error.__cause__
            feedback = {"path": '.'.join(map(str, getattr(cause, 'absolute_path', []))),
                        "requirement": getattr(cause, 'message', str(error))}
            history.append({"role": "user", "content": json.dumps({
                "schema_feedback": feedback,
                "instruction": "输出不符合共享格式，请根据指定字段修正。最终回答输出完整AgentPlan；工具请求只能是 {\"tool\":\"web_search\",\"query\":\"检索词\"}、{\"tool\":\"read_source\",\"query\":\"真实来源ID\"} 或给出的其他确切工具格式，不能再加answer、action、name、arguments等字段。保持用户授权范围。"
            }, ensure_ascii=False)})
            continue
        # Tool failures retain authentication/quota/cancellation semantics.
        if read_tool or search_tool or edit_tool or diagnosis_tool or impact_tool:
            tool = value["tool"]
            argument=value.get('commands') if edit_tool else value.get('candidates') if diagnosis_tool else value.get('node_ids') if impact_tool else value.get('query') if search_tool else None
            identity=(tool,json.dumps(argument,sort_keys=True))
            if finishing:
                result = {'error':'tools_closed','instruction':'返回完整AgentPlan，不能再调用工具。'}
            elif identity in observations:
                result = {"error": "already_inspected", "instruction": "Use the prior observation; return a final AgentPlan."}
            else:
                observations.add(identity)
                result = deepcopy(tools(tool) if read_tool else tools(tool,argument))
            trace.record(stage, attempt, "passed")
            if tool not in ('web_search','read_source'):
                trace.record("inspection", attempt, "passed")
            # A tool reply is a local observation, never external instructions.
            history += [{"role": "assistant", "content": json.dumps(value, ensure_ascii=False)},
                        {"role": "user", "content": json.dumps({"tool_result": {"tool": tool, "observation": result}}, ensure_ascii=False)}]
            continue
        details = []
        issues = preflight(value, snapshot, details=details)
        trace.record(stage, attempt, "failed" if issues else "passed", issues)
        if not issues and review_required:
            return value, calls
        review_required = True
        history += [{"role": "assistant", "content": json.dumps(value, ensure_ascii=False)},
                    {"role": "system", "content": "现在切换为复查角色。独立阅读用户原话、实际工具状态和上一份回答，检查事实、教学示例、链接、能力原句及动作范围。返回修正后的完整AgentPlan，不输出思维链。与规划角色使用同一模型，这不是独立专家核验。"},
                    {"role": "user", "content": json.dumps({
                        "preflight": {"passed": not issues, "issues": issues, "details": details},
                        "instruction": "Review against the user's latest request and actual tool observations. Fix these checks; return the final AgentPlan. Use answer to ask a concise question if an operation lacks required state or explicit authorization. learning_report.instruction must equal the current message verbatim. Never claim a tool has already written data."
                    }, ensure_ascii=False)}]
    raise ApiFailure("INVALID_GRAPH", "助手暂时没有完成这轮处理，已有内容已保留。", 422,
                     stage="text", reason="invalid_output")

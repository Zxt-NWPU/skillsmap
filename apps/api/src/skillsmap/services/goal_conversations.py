"""User-owned drafts; algorithm inference never holds a database transaction."""
from copy import deepcopy
from dataclasses import replace
import json
from sqlalchemy import select
from skillsmap.core.contracts import validate
from skillsmap.core.errors import ApiFailure, new_id, timestamp
from skillsmap.models.entities import GoalConversation
from skillsmap.services.business import BusinessService
from skillsmap.integrations.member_b_algorithm import MemberBAlgorithmAdapter

FIELD_PATHS = ("title", "domain", "purpose", "current_level", "explanation_preference",
               "boundary.included_topics", "boundary.excluded_topics", "boundary.target_depth", "boundary.notes")


def leaf(draft, path):
    return draft.get("boundary", {}).get(path.split(".")[1]) if path.startswith("boundary.") else draft.get(path)


def user_field_state(old_draft, draft, old_states, version, last_turn):
    states = deepcopy(old_states)
    for path in FIELD_PATHS:
        value = leaf(draft, path)
        if leaf(old_draft, path) == value:
            continue
        cleared = value in (None, "", [], "unspecified")
        state = dict(status="cleared" if cleared else "explicit", base_conversation_version=version)
        if last_turn >= 0:
            state["cleared_through_turn_index" if cleared else "source_turn_index"] = last_turn
        states["spec." + path] = state
    return states


def owned_conversation(s, owner, id, lock=False):
    q = select(GoalConversation).where(GoalConversation.id == id, GoalConversation.owner_id == owner)
    if lock:
        q = q.with_for_update().execution_options(populate_existing=True)
    row = s.scalar(q)
    if row is None:
        raise ApiFailure("NOT_FOUND", "找不到目标交流", 404)
    return row


def editable(row, version):
    if row.status != "draft" or row.version != version:
        raise ApiFailure("VERSION_CONFLICT", "交流已更新或已确认，请重新读取", 409)


class GoalConversationService:
    def __init__(self, settings):
        self.settings = settings

    def prepare(self, s, owner, body, id=None):
        row = owned_conversation(s, owner, id) if id else None
        if row:
            editable(row, body["base_conversation_version"])
        old = deepcopy(row.data) if row else None
        if old and len(old["turns"]) >= 20:
            raise ApiFailure("VALIDATION_FAILED", "本次交流已满20轮，请确认草稿或开始新的目标")
        draft = deepcopy(old["draft_spec"]) if old else {}
        patch = body["draft_spec"]
        for key, value in patch.items():
            draft[key] = {**draft.get(key, {}), **deepcopy(value)} if key == "boundary" else deepcopy(value)
        messages = [t["message"] for t in old["turns"]] if old else []
        messages.append(body["message"])
        message = "\n".join(messages)
        if len(message) > 12000 or len(json.dumps(draft, ensure_ascii=False)) > 16000:
            raise ApiFailure("VALIDATION_FAILED", "交流内容过长，请整理目标后重新开始")
        version = row.version if row else 0
        states = user_field_state(old["draft_spec"] if old else {}, draft,
                                  old.get("field_state", {}) if old else {}, version, len(messages) - 2)
        return {"old": old, "draft": draft, "message": message, "current_message": body["message"],
                "base_version": version, "field_state": states}

    def clarify(self, snapshot):
        snapshot = {"base_version": 0, "old": None, "field_state": {},
                    "current_message": snapshot["message"], **snapshot}
        adapter = MemberBAlgorithmAdapter()
        mode = "rules"
        if self.settings.algorithm_mode=='member_b_model':
            from skillsmap.integrations.legacy_model_provider import provider_from_environment,ENV_TIMEOUT,ENV_RETRIES,ENV_BUDGET
            from skillsmap.core.config import local_environment
            from skillsmap.integrations.model_runtime import ContractJSONProvider,model_call_guard
            env={**local_environment(),ENV_TIMEOUT:'8',ENV_RETRIES:'0',ENV_BUDGET:'1'}
            provider=provider_from_environment(env)
            if provider:
                adapter.clarification_provider=ContractJSONProvider(provider,call_guard=model_call_guard(provider,env))
                mode='model'
        if self.settings.algorithm_mode == "member_b_live":
            from skillsmap.integrations.ai_provider import AIRuntime, WorkBuddyGraphProvider, GLMGraphProvider
            runtime = AIRuntime(replace(self.settings, ai_timeout_seconds=min(self.settings.ai_timeout_seconds, 20 if self.settings.ai_provider=="workbuddy" else 8)))
            runtime.require_model()
            # Clarification uses one text call; it never invokes materials/search or graph repair.
            adapter.clarification_provider = (WorkBuddyGraphProvider(runtime) if runtime.provider_id=='workbuddy' else GLMGraphProvider(runtime))
            mode = "model"
        from skillsmap_algorithms.goal_understanding.api import propose_goal_fields
        request = dict(base_conversation_version=snapshot["base_version"], conversation_version=snapshot["base_version"],
                       draft_spec=snapshot["draft"], turns=(snapshot["old"] or {}).get("turns", []),
                       current_message=snapshot["current_message"], field_state=snapshot["field_state"])
        provider = adapter.clarification_provider
        # A legacy provider can only suggest fields. Rules locate explicit user
        # evidence; model completion never writes directly to the saved draft.
        class FieldProvider:
            def propose_fields(self, value):
                if hasattr(provider, "propose_fields"):
                    answer = provider.propose_fields(value)
                else:
                    answer = provider.clarify({**value, "field_output_protocol": {
                        "suggestions": "object keyed by spec.<leaf>; optional advice only, no personal ability facts",
                        "questions": "at most three strings",
                        "instruction": "Return only suggestions and questions. Do not return a full spec or evidence."}})
                if isinstance(answer, dict) and set(answer) <= {"questions", "draft_spec", "field_evidence", "warnings"}:
                    # Legacy provider compatibility is limited to questions;
                    # its old complete-spec/evidence output is not a field proposal.
                    return {"suggestions": {}, "questions": answer.get("questions", [])}
                return answer
        proposed = propose_goal_fields(request, provider=FieldProvider() if provider else None, provider_timeout_seconds=22 if self.settings.ai_provider=="workbuddy" else 8)
        result = proposed["clarification"]
        if self.settings.algorithm_mode == "member_b_live":
            failure = adapter.clarification_provider.last_error
            if failure:
                # Publish a fixed explanation, never a provider's raw exception/body.
                reasons = {
                    "ALGORITHM_TIMEOUT": "目标模型响应超时",
                    "RATE_LIMITED": "目标模型忙碌或额度受限",
                    "JOB_FAILED": "目标模型暂不可用或输出无效",
                }
                reason = reasons.get(failure["code"], "目标模型暂不可用")
                result["warnings"].append(reason + "；已保留规则问题，草稿未被模型改写。")
        return {"mode": mode, "clarification": result, "field_state_updates": proposed["field_state_updates"]}

    def save(self, s, owner, body, snapshot, output, id=None):
        row = owned_conversation(s, owner, id, True) if id else None
        if row:
            editable(row, body["base_conversation_version"])
        now = timestamp()
        old = snapshot["old"]
        data = dict(
            conversation_id=id or new_id(), conversation_version=(row.version + 1) if row else 1,
            status="draft", draft_spec=snapshot["draft"],
            turns=[*(old["turns"] if old else []), {"message": snapshot["current_message"], "clarification": output["clarification"], "created_at": now}],
            mode=output["mode"], goal_id=None, updated_at=now,
            field_state={**snapshot["field_state"], **output.get("field_state_updates", {})},
        )
        validate(data, "GoalConversation")
        if row:
            row.data, row.version, row.updated_at = data, data["conversation_version"], now
        else:
            s.add(GoalConversation(id=data["conversation_id"], owner_id=owner, version=1, status="draft", data=data, updated_at=now))
        return deepcopy(data)

    def confirm(self, s, owner, id, body, *, agent_run_id=None):
        from skillsmap.models.entities import AgentConversation,AgentRun
        # Agent completion locks its thread before the goal draft. Confirmation
        # must use the same order to avoid a PostgreSQL lock inversion.
        linked=list(s.scalars(select(AgentConversation).where(AgentConversation.owner_id==owner,
            AgentConversation.data["goal_conversation_id"].as_string()==id).order_by(AgentConversation.id).with_for_update()))
        for thread in linked:
            active=s.scalar(select(AgentRun).where(AgentRun.conversation_id==thread.id,AgentRun.status=="running"))
            if active and not (agent_run_id and active.id==agent_run_id and active.owner_id==owner
                               and thread.data.get('autonomous') is True):
                raise ApiFailure("VERSION_CONFLICT","对话正在处理，请先停止再确认目标",409)
        authorized_agent = bool(agent_run_id and any(
            thread.data.get('autonomous') is True and (run := s.get(AgentRun, agent_run_id))
            and run.conversation_id == thread.id and run.owner_id == owner and run.status == 'running'
            for thread in linked))
        row = owned_conversation(s, owner, id, True)
        editable(row, body["base_conversation_version"])
        if body["spec"] != row.data["draft_spec"]:
            raise ApiFailure("VALIDATION_FAILED", "确认稿与已保存草稿不同，请先保存采纳或修改后的草稿")
        # Validate the exact user-reviewed document again; a model's ready flag is insufficient.
        if agent_run_id and row.data.get('mode') == 'model':
            from skillsmap.services.agent_goal_flow import complete_agent_input
            agent_run=s.get(AgentRun,agent_run_id)
            authorized = bool(agent_run and agent_run.owner_id==owner and agent_run.status=='running'
                and any(thread.data.get('autonomous') is True and agent_run.conversation_id==thread.id for thread in linked))
            ready = bool(row.data['turns'] and row.data['turns'][-1]['clarification']['ready_to_confirm'])
            if not authorized or not ready or not complete_agent_input(body['spec']):
                raise ApiFailure('VALIDATION_FAILED', '当前对话尚未准备好创建学习目标')
        else:
            # New explicit corrections must be resolved against the saved draft.
            # A manual draft save explicitly reviews the selected fields; model
            # readiness alone is never permission to create a stale Goal.
            states = row.data.get("field_state", {})
            if not authorized_agent and any(value.get("status") == "needs_clarification" for value in states.values()):
                raise ApiFailure("VALIDATION_FAILED", "目标字段仍有待澄清内容，请先采纳或明确修改后保存草稿")
            if not authorized_agent and not row.data.get("draft_review") and len(row.data.get("turns", [])) > 1:
                proposals = row.data["turns"][-1]["clarification"].get("field_proposals", [])
                for item in proposals:
                    if item.get("status") != "explicit":
                        continue
                    actual = leaf(body["spec"], item["field_path"].removeprefix("spec."))
                    expected = item.get("value")
                    operation = item.get("operation")
                    unresolved = (
                        (operation == "set" and actual != expected)
                        or (operation == "clear" and actual not in (None, "", [], "unspecified"))
                        or (operation == "add" and isinstance(expected, list) and any(x not in (actual or []) for x in expected))
                        or (operation == "remove" and isinstance(expected, list) and any(x in (actual or []) for x in expected))
                    )
                    if unresolved:
                        raise ApiFailure("VALIDATION_FAILED", "最新目标更正尚未处理，请先采纳或明确修改后保存草稿")
            result = MemberBAlgorithmAdapter().clarify({"spec": body["spec"], "message": "\n".join(t["message"] for t in row.data["turns"])})
            if not result["ready_to_confirm"]:
                raise ApiFailure("VALIDATION_FAILED", "请补齐确认稿：" + "；".join(result["questions"]))
        service = BusinessService(self.settings)
        goal = service.create_goal(s, owner, body["spec"])
        confirmed = service.revise_goal(s, owner, goal["goal_id"], {"base_goal_version": 1, "spec": body["spec"], "confirm": True})
        row.status, row.version, row.updated_at = "confirmed", row.version + 1, timestamp()
        row.data = {**row.data, "status": "confirmed", "conversation_version": row.version, "goal_id": goal["goal_id"], "draft_spec": deepcopy(body["spec"]), "updated_at": row.updated_at}
        for thread in linked:
            thread.goal_id=goal["goal_id"];thread.version+=1;thread.updated_at=row.updated_at
            thread.data={**thread.data,"goal_id":goal["goal_id"],"title":body["spec"]["title"]}
        validate(row.data, "GoalConversation")
        return confirmed

    def save_draft(self, s, owner, id, body):
        row = owned_conversation(s, owner, id, True)
        editable(row, body["base_conversation_version"])
        draft = deepcopy(row.data["draft_spec"])
        for key, value in body["draft_spec"].items():
            draft[key] = {**draft.get(key, {}), **deepcopy(value)} if key == "boundary" else deepcopy(value)
        if len(json.dumps(draft, ensure_ascii=False)) > 16000:
            raise ApiFailure("VALIDATION_FAILED", "草稿过长，请整理后保存")
        # Only user-chosen fields enter the draft. No provider, search or new turn.
        review = MemberBAlgorithmAdapter().clarify({"spec": draft, "message": ""})
        now = timestamp()
        data = {**deepcopy(row.data), "conversation_version": row.version + 1,
                "draft_spec": draft, "draft_review": review, "updated_at": now}
        data["field_state"] = user_field_state(row.data["draft_spec"], draft,
            row.data.get("field_state", {}), row.version + 1, len(row.data["turns"]) - 1)
        # Supplying an unchanged field is also an explicit user review, e.g.
        # deliberately keeping an earlier purpose after a domain correction.
        for name, value in body["draft_spec"].items():
            paths = ["boundary." + key for key in value] if name == "boundary" else [name]
            for path in paths:
                current = leaf(draft, path)
                data["field_state"]["spec." + path] = {
                    **data["field_state"].get("spec." + path, {}),
                    "status": "cleared" if current in (None,"",[],"unspecified") else "explicit",
                    "base_conversation_version": row.version + 1}
        validate(data, "GoalConversation")
        row.data, row.version, row.updated_at = data, data["conversation_version"], now
        return deepcopy(data)

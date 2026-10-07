"""User-owned drafts; algorithm inference never holds a database transaction."""
from copy import deepcopy
from dataclasses import replace
import json
from sqlalchemy import select
from skillsmap.core.contracts import validate
from skillsmap.core.errors import ApiFailure, new_id, timestamp
from skillsmap.core.config import local_environment
from skillsmap.models.entities import GoalConversation
from skillsmap.services.business import BusinessService
from skillsmap.integrations.member_b_algorithm import MemberBAlgorithmAdapter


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
        return {"old": old, "draft": draft, "message": message, "current_message": body["message"]}

    def clarify(self, snapshot):
        adapter = MemberBAlgorithmAdapter()
        mode = "rules"
        if self.settings.algorithm_mode == "member_b_model":
            from skillsmap_algorithms.graph_generation import provider as p
            # One bounded synchronous clarification call, independent of generation budgets.
            env = local_environment()
            try:
                env[p.ENV_TIMEOUT] = str(min(float(env.get(p.ENV_TIMEOUT, "8")), 8))
                env[p.ENV_RETRIES] = "0"
                env[p.ENV_BUDGET] = "1"
                adapter.clarification_provider = p.provider_from_environment(env)
                if adapter.clarification_provider is None:
                    raise ValueError("disabled")
                mode = "model"
            except (ValueError, p.ModelProviderError):
                raise ApiFailure("JOB_FAILED", "目标澄清模型配置无效；草稿保留，请检查服务器配置", 503, True) from None
        elif self.settings.algorithm_mode == "member_b_live":
            from skillsmap.integrations.ai_provider import AIRuntime, GLMGraphProvider
            runtime = AIRuntime(replace(self.settings, ai_timeout_seconds=min(self.settings.ai_timeout_seconds, 8)))
            runtime._require(runtime.settings.glm_api_key, "目标澄清模型")
            # Clarification uses one text call; it never invokes materials/search or graph repair.
            adapter.clarification_provider = GLMGraphProvider(runtime)
            mode = "model"
        result = adapter.clarify({"message": snapshot["message"], "spec": snapshot["draft"]})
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
        return {"mode": mode, "clarification": result}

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
        )
        validate(data, "GoalConversation")
        if row:
            row.data, row.version, row.updated_at = data, data["conversation_version"], now
        else:
            s.add(GoalConversation(id=data["conversation_id"], owner_id=owner, version=1, status="draft", data=data, updated_at=now))
        return deepcopy(data)

    def confirm(self, s, owner, id, body):
        row = owned_conversation(s, owner, id, True)
        editable(row, body["base_conversation_version"])
        if body["spec"] != row.data["draft_spec"]:
            raise ApiFailure("VALIDATION_FAILED", "确认稿与已保存草稿不同，请先保存采纳或修改后的草稿")
        # Validate the exact user-reviewed document again; a model's ready flag is insufficient.
        result = MemberBAlgorithmAdapter().clarify({"spec": body["spec"], "message": "\n".join(t["message"] for t in row.data["turns"])})
        if not result["ready_to_confirm"]:
            raise ApiFailure("VALIDATION_FAILED", "请补齐确认稿：" + "；".join(result["questions"]))
        service = BusinessService(self.settings)
        goal = service.create_goal(s, owner, body["spec"])
        confirmed = service.revise_goal(s, owner, goal["goal_id"], {"base_goal_version": 1, "spec": body["spec"], "confirm": True})
        row.status, row.version, row.updated_at = "confirmed", row.version + 1, timestamp()
        row.data = {**row.data, "status": "confirmed", "conversation_version": row.version, "goal_id": goal["goal_id"], "draft_spec": deepcopy(body["spec"]), "updated_at": row.updated_at}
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
        validate(data, "GoalConversation")
        row.data, row.version, row.updated_at = data, data["conversation_version"], now
        return deepcopy(data)

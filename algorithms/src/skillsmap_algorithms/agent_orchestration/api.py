"""A bounded supervisor proposes real tools, never claims unexecuted work."""
from copy import deepcopy
import hashlib
import json
import re

METHOD_VERSION = "conversation-supervisor-v1"
KINDS = {"generate", "expand", "manual", "rollback", "next_steps", "clarify_goal", "answer"}


def decide_turn(context, *, provider=None):
    """Caller owns authorization, persistence, execution and paid-call budgets.

    An optional provider returns only {kind, instruction, node_id,
    target_graph_version}. Unknown fields or forged node IDs fail closed.
    One routing call maximum; no recursive model/tool loop.
    """
    ctx = deepcopy(context)
    message = ctx["message"].strip()
    if not message or len(message) > 2000:
        raise ValueError("message must contain 1..2000 characters")
    result = dict(status="reply", reply="请说明想生成、细分、补充或回退的内容；学习问题可使用图文答疑。",
                  questions=[], action=None, method_version=METHOD_VERSION, model_calls=0)
    if ctx.get("pending_action") or ctx.get("pending_job"):
        return {**result, "status": "waiting", "reply": "上一项行动仍在待确认或处理中，请先处理或停止它。"}
    if ctx.get("pending_patch"):
        return {**result, "status": "waiting", "reply": "已有候选待审，请先审阅、接受或否决；尚未修改正式地图。"}
    if re.search(r"不要|别|不需要|不用|取消|能否|能不能|怎么|如何", message):
        return result
    choice = None
    if provider is not None:
        result["model_calls"] = 1
        try:
            choice = provider.decide({"message": message, "goal": ctx.get("goal"),
                "nodes": [{"node_id": n["node_id"], "title": n["title"]} for n in (ctx.get("graph") or {}).get("nodes", [])][:200],
                "focus_node_id": ctx.get("focus_node_id"), "allowed_kinds": sorted(KINDS)})
            if not isinstance(choice, dict) or set(choice) - {"kind", "instruction", "node_id", "target_graph_version"}:
                raise ValueError("unexpected intent fields")
            if choice.get("kind") not in KINDS:
                raise ValueError("unknown tool")
            if choice.get("instruction") is not None and (not isinstance(choice["instruction"], str) or len(choice["instruction"]) > 2000):
                raise ValueError("invalid instruction")
        except Exception:
            return {**result, "status": "blocked", "reply": "行动理解失败；没有执行或修改任何数据，请明确说明操作。"}
    if choice is None:
        # Negation and questions must not accidentally cause mutations.
        if re.search(r"不要|别|不需要|不用|取消|能否|能不能|怎么|如何", message):
            return result
        if not ctx.get("goal"):
            kind = "clarify_goal"
        elif re.search(r"回退|退回|恢复.*版本", message):
            kind = "rollback"
        elif re.search(r"细分|展开|拆分", message):
            kind = "expand"
        elif re.search(r"补充|添加.*知识点", message):
            kind = "manual"
        elif re.search(r"下一步|下一站|学习路线|规划路线", message):
            kind = "next_steps"
        elif re.search(r"生成|建树|建立.*(地图|技能树)|创建.*(地图|技能树)", message):
            kind = "generate"
        else:
            return result
        choice = {"kind": kind, "instruction": message}
    kind = choice["kind"]
    if kind == "answer":
        return result
    goal, graph = ctx.get("goal"), ctx.get("graph")
    if kind != "clarify_goal" and (not goal or goal.get("status") != "confirmed"):
        return {**result, "status": "clarify", "reply": "请先审查并确认目标边界。", "questions": ["本次目标与范围是什么？"]}
    if kind == "generate" and graph:
        return {**result, "status": "blocked", "reply": "当前已有地图，请细分节点或提出局部修订。"}
    node_id = choice.get("node_id") or ctx.get("focus_node_id")
    nodes = (graph or {}).get("nodes", [])
    named = [n["node_id"] for n in nodes if n["title"] and n["title"] in message]
    if choice.get("node_id") is None and len(named) == 1:
        node_id = named[0]
    if kind in {"expand", "manual"} and node_id not in {n["node_id"] for n in nodes}:
        return {**result, "status": "clarify", "reply": "没有明确当前地图中的目标节点。", "questions": ["请选择或写出需要修改的节点。"]}
    if len(named) > 1 and choice.get("node_id") is None and kind in {"expand", "manual"}:
        return {**result, "status": "clarify", "reply": "提到了多个节点，请明确选择一个。", "questions": ["本次要修改哪个节点？"]}
    target = choice.get("target_graph_version")
    if kind == "rollback":
        if target is None:
            match = re.search(r"(?:版本|第)\s*(\d+)", message)
            target = int(match.group(1)) if match else None
        if type(target) is not int or target < 1 or target >= (goal or {}).get("graph_version", 0):
            return {**result, "status": "clarify", "reply": "请提供可回退的历史版本。", "questions": ["要回退到哪个更早版本？"]}
    if kind not in ctx.get("available_tools", KINDS):
        return {**result, "status": "blocked", "reply": "当前服务器尚未配置此工具，没有执行操作。"}
    params = dict(node_id=node_id if kind in {"expand", "manual"} else None,
                  instruction=choice.get("instruction") or message,
                  target_graph_version=target if kind == "rollback" else None)
    identity = [ctx["conversation_id"], ctx["message_id"], kind, params,
                (goal or {}).get("goal_version", 0), (goal or {}).get("graph_version", 0)]
    action_id = "action-" + hashlib.sha256(json.dumps(identity, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:32]
    action = dict(action_id=action_id, kind=kind, parameters=params,
                  base_goal_version=(goal or {}).get("goal_version", 0),
                  base_graph_version=(goal or {}).get("graph_version", 0), requires_confirmation=True)
    return {**result, "status": "proposed", "reply": "已提出行动，尚未执行。请确认后继续；生成结果仍需独立复核。", "action": action}

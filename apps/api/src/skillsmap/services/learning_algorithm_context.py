"""Read-only B algorithms over one owned graph and authenticated evidence snapshot."""
from copy import deepcopy
import hashlib
import json

from sqlalchemy import select, inspect

from skillsmap.core.errors import ApiFailure, timestamp
from skillsmap.models.entities import AgentConversation, CapabilityTransfer, Goal, LearnerEvent, RulePractice, LearningSprint
from skillsmap.services.graph_service import goal_payload
from skillsmap.integrations.member_b_algorithm import _modules


DECISION_BASIS_VERSION = "authorized-learning-basis-v1"
ALGORITHM_CONTEXT_VERSION = "member-b-shared-learning-context-v1"


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False, default=str)


def _fingerprint(value):
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _graph_content_fingerprint(graph):
    """Hash proposed/final map content while ignoring its assigned version numbers."""
    value = deepcopy(graph or {})
    value.pop("working_patch_id", None)
    if "goal_version" in value:
        value["goal_version"] = 0
    if "graph_version" in value:
        value["graph_version"] = 0
    return _fingerprint(value)


def _source_projection(graph, linked_resources=()):
    """Keep source state separate so the workspace can explain a source-only change."""
    return {"graph_sources": deepcopy((graph or {}).get("sources", [])),
            "node_resources": sorted(deepcopy(list(linked_resources)),
                key=lambda item: (item["node_id"], item["source"]["url"]))}


def _explicit_preferences(goal, s=None):
    """Only authenticated goal preferences and persisted sprint settings."""
    spec = getattr(goal, "spec", {}) or {}
    value = {"explanation_preference": deepcopy(spec.get("explanation_preference")),
            # This codebase has no persistent server-side resource difficulty profile.
            "resource_difficulty": None}
    if s is not None and inspect(s.connection()).has_table('learning_sprints'):
        row=s.scalar(select(LearningSprint).where(LearningSprint.goal_id==goal.id,LearningSprint.owner_id==goal.owner_id))
        if row:value['learning_sprint']=dict(sprint_id=row.id,version=row.version,status=row.data['status'],constraints=deepcopy(row.data['constraints']))
    return value


def _transfer_rows(s, owner, goal_id):
    rows = list(s.scalars(select(CapabilityTransfer).where(
        CapabilityTransfer.owner_id == owner,
        CapabilityTransfer.target_goal_id == goal_id,
        CapabilityTransfer.status == "active",
    ).order_by(CapabilityTransfer.id).limit(501)))
    if len(rows) > 500:
        raise ApiFailure("VALIDATION_FAILED", "能力映射过多，请撤销不用的映射")
    return rows


def feedback_hint(record, binding):
    scope=deepcopy(binding['scope'])
    scope['coverage']=deepcopy(record['coverage'])
    return dict(record_id=record['record_id'],goal_id=binding['goal_id'],node_id=binding['node_id'],
        goal_version=binding['goal_version'],graph_version=binding['graph_version'],scope=scope,
        updated_at=record['created_at'],basis='ai_feedback',outcome=record.get('outcome'),
        independence=record['independence'])


def _practice_feedback(s, owner, goal, graph, working_patch_id, threads):
    """Read stored practice separately from authenticated mastery evidence."""
    rows=list(s.scalars(select(RulePractice).where(RulePractice.owner_id==owner,
        RulePractice.goal_id==goal.id, RulePractice.status=='answered').order_by(RulePractice.id).limit(10001)))
    if len(rows)>10000:
        raise ApiFailure('VALIDATION_FAILED','练习反馈过多，不能截断计算建议')
    values=[]
    for row in rows:
        data=row.data
        if not data.get('outcome') or data.get('scope_match')!='matched':continue
        values.append(dict(record_id=row.id,goal_id=goal.id,node_id=data['node_id'],
            goal_version=data['goal_version'],graph_version=data['graph_version'],
            scope=deepcopy(data['public_template']['scope']),updated_at=row.updated_at,
            basis='rule_practice',outcome=deepcopy(data['outcome'])))
    from skillsmap.services.practice_evidence import EvidenceScope, question_index
    evidence_scope=EvidenceScope(goal,graph,working_patch_id)
    original=question_index([t for t in threads if t.owner_id==owner and t.goal_id==goal.id])
    for thread in threads:
        if thread.owner_id!=owner or thread.goal_id!=goal.id:continue
        for message in thread.data.get('messages',[]):
            for action in message.get('actions',[]):
                data=action.get('data',{});record=data.get('practice');binding=data.get('_practice_basis')
                if (action.get('status')!='completed' or not record or record.get('stage')!='feedback'
                    or not binding or evidence_scope.reason(binding,original.get(record.get('question_id')))):continue
                # The server checked content continuity. Original records/bases remain
                # unchanged; only this unverified adapter projection uses current versions.
                values.append(feedback_hint(record,{**binding,'goal_version':goal.goal_version,
                    'graph_version':goal.graph_version}))
    if len(values)>20000:
        raise ApiFailure('VALIDATION_FAILED','练习反馈过多，不能截断计算建议')
    return sorted(values,key=lambda item:(item['updated_at'],item['record_id']))


def _basis(goal, graph, owner, working_patch_id, raw_event_rows, projected_events,
           trusted_ids, transfers, transfer_validity, source_goal_snapshots,
           methods, *, preferences=None, linked_resources=(), practice_feedback=()):
    """Content-only binding. Read timestamps/nonces never enter this fingerprint."""
    raw_events = [{"owner_id": row.owner_id, "goal_id": row.goal_id, "event_id": row.id,
                   "recorded_at": row.recorded_at, "data": deepcopy(row.data)}
                  for row in raw_event_rows]
    raw_events.sort(key=lambda item: (item["goal_id"], item["recorded_at"], item["event_id"]))
    transfer_values = [{"transfer_id": row.id, "owner_id": row.owner_id,
        "source_goal_id": row.source_goal_id, "target_goal_id": row.target_goal_id,
        "status": row.status, "updated_at": row.updated_at, "data": deepcopy(row.data),
        "currently_valid": bool(transfer_validity.get(row.id, False))}
        for row in transfers]
    transfer_values.sort(key=lambda item: item["transfer_id"])
    components = {
        "target": {"owner_id": owner, **goal_payload(goal)},
        "graph": {k: deepcopy(v) for k, v in (graph or {}).items()
                  if k not in ("sources", "working_patch_id")},
        "working_draft": {"working_patch_id": working_patch_id},
        "evidence": {"raw_events": raw_events,
                     "practice_feedback": deepcopy(list(practice_feedback)),
                     "projected_events": sorted((deepcopy(e) for e in projected_events),
                         key=lambda e: (e.get("goal_id", ""), e.get("recorded_at", ""), e.get("event_id", "")))},
        "trust": {"trusted_event_ids": sorted(trusted_ids)},
        "mappings": {"rows": transfer_values,
                     "source_goals": source_goal_snapshots},
        "sources": _source_projection(graph, linked_resources),
        # Per-message UI choices and model guesses are deliberately not read here.
        "preferences": deepcopy(preferences if preferences is not None else {}),
        "methods": {"basis": DECISION_BASIS_VERSION,
                    "context": ALGORITHM_CONTEXT_VERSION, **methods},
    }
    hashes = {name: _fingerprint(value) for name, value in components.items()}
    basis_id = "db-" + _fingerprint({"version": DECISION_BASIS_VERSION,
                                    "components": hashes})
    return {"decision_basis_id": basis_id, "decision_basis_components": hashes}


def algorithm_context(s, owner, goal, graph, settings=None, *, working_patch_id=None,
                      node_id=None, rank_all_resources=False,
                      lock_state=False, additional_feedback=()):
    """Compute ledger, rule plan and resource matches from the same authorized snapshot.

    ``history_cutoff`` is an operational read cutoff and intentionally excluded from
    the stable decision basis. Raw event timestamps/content and effective trust state
    are included instead. This function never calls a model, search provider or writes.
    """
    transfers = _transfer_rows(s, owner, goal.id) if graph else []
    if lock_state and graph:
        # Event writers lock their goal. Lock target and mapped source goals in a
        # stable order before taking the evidence/trust snapshot used by a worker.
        goal_ids = sorted({goal.id} | {row.source_goal_id for row in transfers})
        locked = {}
        for goal_id in goal_ids:
            row = s.scalar(select(Goal).where(Goal.id == goal_id, Goal.owner_id == owner)
                .with_for_update().execution_options(populate_existing=True))
            if row:
                locked[goal_id] = row
        goal = locked.get(goal.id, goal)
        transfers = _transfer_rows(s, owner, goal.id)
    rows = list(s.scalars(select(LearnerEvent).where(
        LearnerEvent.owner_id == owner, LearnerEvent.goal_id == goal.id,
    ).order_by(LearnerEvent.recorded_at, LearnerEvent.id).limit(10001)))
    if len(rows) > 10000:
        raise ApiFailure("VALIDATION_FAILED", "学习记录过多，不能截断计算能力账本")
    now = timestamp()
    result = dict(history_cutoff=now, event_count=len(rows), ledger={}, plan={},
                  resources=[], unmapped_events=[deepcopy(r.data) for r in rows],
                  origins={}, ranking=dict(items=[], rejected=[], warnings=[]), warnings=[])
    originals = [deepcopy(r.data) for r in rows]
    events = [e for e in originals if e.get("scope", {}).get("coverage")
              and str(e.get("scope", {}).get("context", "")).strip()]
    transfer_validity = {}
    source_goal_snapshots = []
    basis_raw_rows = list(rows)
    if not graph:
        source_goals = sorted({row.source_goal_id for row in transfers})
        for source_goal_id in source_goals:
            source_goal = s.scalar(select(Goal).where(Goal.id == source_goal_id,
                                                     Goal.owner_id == owner))
            if source_goal:
                source_goal_snapshots.append({"goal_id": source_goal.id,
                    "goal_version": source_goal.goal_version,
                    "graph_version": source_goal.graph_version,
                    "spec": deepcopy(source_goal.spec)})
        basis = _basis(goal, graph, owner, working_patch_id, basis_raw_rows, [], set(),
            transfers, transfer_validity, source_goal_snapshots, {"status": "no_graph"},
            preferences=_explicit_preferences(goal,s))
        result.update(basis)
        return result

    node = next((n for n in graph["nodes"] if n["node_id"] == node_id), None)
    if node_id and node is None:
        raise ApiFailure("NOT_FOUND", "找不到当前节点", 404)
    _modules()
    from skillsmap_algorithms.learner_modeling.api import build_learner_state_from_business
    from skillsmap_algorithms.learner_modeling.transfers import project_events
    from skillsmap_algorithms.planning.api import plan_next_actions, METHOD_VERSION as PLANNING_VERSION
    from skillsmap_algorithms.resource_ranking.api import rank_resources, METHOD_VERSION as RANKING_VERSION
    from skillsmap.services.formal_checks import trusted_ids
    from skillsmap.services.capability_transfers import active_inputs
    threads = list(s.scalars(select(AgentConversation).where(
        AgentConversation.owner_id == owner, AgentConversation.goal_id == goal.id)))
    feedback = _practice_feedback(s, owner, goal, graph, working_patch_id, threads)
    # Only the server's current atomic turn may supply a not-yet-appended record.
    known_feedback={item['record_id'] for item in feedback}
    feedback.extend(deepcopy(item) for item in additional_feedback
                    if item['record_id'] not in known_feedback)
    feedback.sort(key=lambda item:(item['updated_at'],item['record_id']))

    local_ids = {n["node_id"]: "local-" + hashlib.sha256(
        (goal.id + "\0" + n["node_id"]).encode()).hexdigest()[:32]
        for n in graph["nodes"] if not n["scope"].get("capability_id")}
    aligned_ids = {e["event_id"] for e in events}
    unmapped = {e["event_id"] for e in originals if e["event_id"] not in aligned_ids}
    formal = not working_patch_id and graph.get("graph_version", 0) > 0
    trusted = trusted_ids(s, owner, events, settings) if formal else set()
    origins, warnings = {}, []
    superseded = {e.get("supersedes_event_id") for e in originals}
    events = [e for e in events if e["event_id"] not in superseded]
    active_links = []
    if formal:
        active_links, transfer_warnings = active_inputs(s, owner, goal, graph)
        warnings.extend(transfer_warnings)
    active_ids = {link.id for link in active_links}
    from skillsmap.services.capability_transfers import reviewed as is_reviewed
    for transfer in transfers:
        transfer_validity[transfer.id] = transfer.id in active_ids
    source_goal_ids = sorted({row.source_goal_id for row in transfers})
    source_goals = {}
    for source_goal_id in source_goal_ids:
        source_goal = s.scalar(select(Goal).where(Goal.id == source_goal_id,
                                                 Goal.owner_id == owner))
        if not source_goal:
            continue
        from skillsmap.services.graph_service import current_graph
        source_graph = current_graph(s, source_goal)
        source_goals[source_goal_id] = (source_goal, source_graph)
        source_goal_snapshots.append({"goal_id": source_goal.id,
            "goal_version": source_goal.goal_version,
            "graph_version": source_goal.graph_version,
            "spec": deepcopy(source_goal.spec),
            "graph": source_graph})

    by_goal = {}
    for link in active_links:
        if link.source_goal_id not in by_goal:
            source_goal = source_goals.get(link.source_goal_id, (None, None))[0]
            source_rows = []
            if source_goal:
                source_rows = list(s.scalars(select(LearnerEvent).where(
                    LearnerEvent.owner_id == owner, LearnerEvent.goal_id == link.source_goal_id,
                ).order_by(LearnerEvent.recorded_at, LearnerEvent.id).limit(10001)))
                if len(source_rows) > 10000:
                    raise ApiFailure("VALIDATION_FAILED", "来源记录过多，不能截断复用")
                basis_raw_rows.extend(source_rows)
            by_goal[link.source_goal_id] = [deepcopy(r.data) for r in source_rows]
        source_events = by_goal[link.source_goal_id]
        target_id = link.data["target_node_id"]
        source_scope = link.data["source_scope"]
        source_node_id = link.data["source_node_id"]
        target_scope = link.data["target_scope"]
        target_identity = target_scope.get("capability_id") or local_ids[target_id]
        source_trusted = trusted_ids(s, owner, source_events, settings)
        mapped, checked, refs = project_events(source_events, transfer_id=link.id,
            source_node_id=source_node_id, source_scope=source_scope,
            target_node_id=target_id, target_scope=target_scope,
            target_identity=target_identity, reviewed=is_reviewed(link, s, settings),
            trusted_event_ids=source_trusted, history_cutoff=now)
        events.extend(mapped); trusted.update(checked); origins.update(refs)

    if len(events) > 20000:
        raise ApiFailure("VALIDATION_FAILED", "映射后的记录过多，不能截断计算")
    events.sort(key=lambda e: (e["recorded_at"], e["event_id"]))
    ledger = build_learner_state_from_business(events, graph, now,
        server_trusted_event_ids=trusted,
        server_trusted_event_order={e["event_id"]: i for i, e in enumerate(events)},
        server_scope_map={"node_to_capability": local_ids})
    from skillsmap.services.transfer_proofs import construct
    result["server_transfer_proofs"] = construct(s, owner, goal, graph, ledger, now, settings) if formal else []
    unmapped.update(ledger.get("unmapped_event_refs", []))
    plan = plan_next_actions(dict(goal=goal_payload(goal), graph=graph, capability_state=ledger,
                                 history_cursor=now, budgets={"max_actions": 5}, practice_feedback=feedback))
    if graph["goal_version"] != goal.goal_version:
        plan = {**plan, "status": "needs_input", "actions": [], "selected_action": None}
        warnings.append("地图依据旧目标边界，请先更新地图；当前不推荐执行动作。")
    target_nodes = [node] if node else (graph["nodes"] if rank_all_resources else [])
    ranking_by_node = {}
    sources = list(graph.get("sources", []))
    from skillsmap.services.agent_resources import node_resources
    linked_resources = node_resources(threads, graph)
    for target_node in target_nodes:
        references = set(target_node.get("evidence_refs", []))
        candidates, seen = [], set()
        bound_links = [item["source"] for item in linked_resources
                       if item["node_id"] == target_node["node_id"]]
        for source in sources + bound_links:
            source_id = source["source_id"]
            if (source not in bound_links and source_id not in references) or source["url"] in seen:
                continue
            from skillsmap.integrations.resource_metadata import display_source
            source = display_source(source)
            if source is None:continue
            seen.add(source["url"])
            candidates.append(dict(resource=dict(resource_id=source_id, url=source["url"],
                type="other", platform="外部来源", title=source["title"], difficulty="unknown",
                quality_basis=[], verification_status=source["verification_status"],
                checked_at=source["checked_at"]), match_context={"node_ids": [target_node["node_id"]]}))
        ranking_by_node[target_node["node_id"]] = rank_resources(dict(
            target_node_id=target_node["node_id"], target_node=target_node, graph=graph,
            available_resources=candidates, capability_state=ledger))
    if node:
        ranking = ranking_by_node.get(node["node_id"], result["ranking"])
        resources = [{**deepcopy(item), "node_id": node["node_id"]}
                     for item in ranking["items"]]
        warnings.extend(ranking.get("warnings", []))
        if ranking.get("rejected"):
            warnings.append("部分资料未通过推荐准入，已保留拒绝原因，未回退推荐。")
    elif rank_all_resources:
        ranking = {"items": [], "rejected": [], "warnings": []}
        resources = []
        for target_node_id, value in ranking_by_node.items():
            ranking["items"].extend({**deepcopy(item), "node_id": target_node_id}
                                    for item in value["items"])
            ranking["rejected"].extend({**deepcopy(item), "node_id": target_node_id}
                                       for item in value.get("rejected", []))
            ranking["warnings"].extend(value.get("warnings", []))
        resources = ranking["items"]
        warnings.extend(ranking["warnings"])
    else:
        ranking, resources = result["ranking"], []
    methods = {"ledger": ledger.get("state_version", "unknown"),
        "planning": plan.get("method_version", PLANNING_VERSION),
        "resource_ranking": RANKING_VERSION,
        "budgets": {"max_actions": 5}}
    basis = _basis(goal, graph, owner, working_patch_id, basis_raw_rows, events, trusted,
        transfers, transfer_validity, source_goal_snapshots, methods,
        preferences=_explicit_preferences(goal,s), linked_resources=linked_resources, practice_feedback=feedback)
    result.update(ledger=ledger, plan=plan, resources=resources, ranking=ranking,
        unmapped_events=[e for e in originals if e["event_id"] in unmapped],
        origins=origins, warnings=warnings + ["学习自述与独立验证分开；资料匹配不证明内容质量。"],
        ranking_by_node=ranking_by_node, **basis)
    return result

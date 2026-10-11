"""Private post-generation evidence. Browsers never supply reviewer identities/keys."""
from copy import deepcopy
from dataclasses import dataclass
from sqlalchemy import select
from skillsmap.core.errors import timestamp, ApiFailure
from skillsmap.models.entities import CandidateReviewRecord
from skillsmap.services.graph_service import goal_payload, current_graph


@dataclass(frozen=True)
class ReviewDependencies:
    reviewer: object
    trusted_identity: dict
    attestation_key: bytes
    authorized_user_ids: frozenset[str] = frozenset()
    configuration_source: str = "server_injected"


def configured_human_review(settings):
    """One explicitly appointed account; no browser-selected expert identity."""
    id=settings.human_reviewer_user_id
    key=settings.review_attestation_key.encode()
    if not id or len(key)<32:return None
    return ReviewDependencies(None,dict(reviewer_id="account:"+id,kind="human",
        method_version="human-decision-submission-v1",identity_source="server",
        independent_from_generator=True,independence_basis="Operator-appointed human reviewing model proposals"),
        key,frozenset({id}),"appointed_account")


def independent_review_configuration(settings):
    """There is no independent model source in the WorkBuddy-only runtime."""
    if not getattr(settings, "independent_review_enabled", False):
        return {"status": "disabled", "reason": "feature_disabled"}
    return {"status": "not_configured", "reason": "independent_reviewer_source_unavailable"}


def build_independent_review_dependencies(settings, runtime=None):
    """Never treat same-model WorkBuddy self-check as independent review."""
    return None


def modules():
    from skillsmap.integrations.member_b_algorithm import _modules
    _modules()
    from skillsmap_algorithms.graph_evolution.review import review_candidate, validate_review_binding
    return review_candidate, validate_review_binding


def prepare_review(candidate, goal, graph, materials, mode, dependencies=None, generation_identity=None, cancelled=None):
    review, _ = modules()
    generation = generation_identity or {"provider_id":mode, "model":"unresolved"}
    # Search results are summaries, even if they happen to contain a long quote.
    sources = [{**deepcopy(item), **({"read_status":"summary_only"} if mode == "member_b_live" else {})} for item in materials]
    data = dict(candidate=deepcopy(candidate), goal=deepcopy(goal), graph=deepcopy(graph), materials=sources,
                generation_identity=generation)
    reviewer = dependencies.reviewer if dependencies else None
    if cancelled is not None and hasattr(reviewer, "with_cancellation"):
        reviewer = reviewer.with_cancellation(cancelled)
    data["report"] = review(candidate,goal=goal,base_graph=graph,materials=sources,
        reviewer=reviewer,
        trusted_reviewer=dependencies.trusted_identity if dependencies else None,
        generation_identity=generation,attestation_key=dependencies.attestation_key if dependencies else None)
    return data


def candidate_from_patch(patch, record):
    return {**{k:deepcopy(v) for k,v in patch.data.items() if k not in ("patch_id","status","created_at","review_summary")},
            "method_version":record.data["candidate"]["method_version"]}


def binding(session, patch, goal, dependencies, settings=None):
    record = session.get(CandidateReviewRecord,patch.id)
    if record and record.data.get("appointed_human_reviewer_user_id"):
        appointed = configured_human_review(settings) if settings else dependencies
        if appointed is None and dependencies and dependencies.configuration_source == "server_injected" and dependencies.trusted_identity.get("kind") == "human":
            appointed = dependencies
        if not appointed or record.data["appointed_human_reviewer_user_id"] not in appointed.authorized_user_ids:
            return record, {"status":"pending","binding_valid":False,"authorized_for_publication":False}
        dependencies = appointed
    if record and record.data.get("human_reviewer_user_id"):
        from skillsmap.services.human_reviews import dependencies_for
        try:
            dependencies=dependencies_for(session,record.data['human_reviewer_user_id'],settings)
        except ApiFailure:
            return record, {"status":"pending","binding_valid":False,"authorized_for_publication":False}
    if record is None or dependencies is None:
        return record, {"status":"pending","binding_valid":False,"authorized_for_publication":False}
    report = record.data.get("report", {})
    if report.get("status") == "pending" and report.get("integrity", {}).get("algorithm") == "none":
        return record, {"status":"pending","binding_valid":False,"authorized_for_publication":False}
    _, validate = modules()
    data=record.data
    checked=validate(data["report"],candidate_from_patch(patch,record),goal=goal_payload(goal),
        base_graph=current_graph(session,goal),materials=data["materials"],
        trusted_reviewer=dependencies.trusted_identity,generation_identity=data["generation_identity"],
        attestation_key=dependencies.attestation_key)
    return record, checked


def public_summary(session, patch, goal, dependencies=None, settings=None):
    record, checked = binding(session,patch,goal,dependencies,settings)
    report=record.data["report"] if record else {}
    checks=report.get("checks",[])
    manual = configured_human_review(settings) if settings else None
    if record and record.data.get("appointed_human_reviewer_user_id"):
        dependencies = manual or dependencies
    kind = dependencies.trusted_identity.get("kind", "unconfigured") if dependencies else "unconfigured"
    if record and record.data.get("human_reviewer_user_id") and settings:
        try:
            from skillsmap.services.human_reviews import dependencies_for
            dependencies=dependencies_for(session,record.data['human_reviewer_user_id'],settings)
            kind='human'
        except ApiFailure:
            kind='unconfigured'
    return dict(patch_id=patch.id,status=checked["status"],binding_valid=bool(checked.get("binding_valid")),
        authorized_for_publication=bool(checked.get("authorized_for_publication")),
        can_review=bool((manual and patch.owner_id in manual.authorized_user_ids) or (dependencies and kind=="human" and patch.owner_id in dependencies.authorized_user_ids)),
        checked_at=record.checked_at if record else None,
        reviewer_kind=kind if kind in ("human","independent_model","simulated","rule") else "unconfigured",
        reviewer_configured=bool(dependencies),
        checks={key:sum(c.get("status")==key for c in checks) for key in ("passed","failed","pending")})


def patch_payload(session, patch, goal, dependencies=None, settings=None):
    return {**deepcopy(patch.data), "review_summary":public_summary(session,patch,goal,dependencies,settings)}


def ensure_publication(session, patch, goal, dependencies, settings=None):
    _, checked=binding(session,patch,goal,dependencies,settings)
    if not checked.get("authorized_for_publication"):
        raise ApiFailure("INVALID_GRAPH","候选没有与当前内容、版本和来源绑定的有效独立复核",409)


def store_review(session, owner, patch_id, data):
    record=CandidateReviewRecord(patch_id=patch_id,owner_id=owner,data=data,checked_at=timestamp())
    session.add(record)
    return record


def human_context(s,owner,patch_id,dependencies):
    from skillsmap.models.entities import Patch
    from skillsmap.repositories.database import owned_goal
    from skillsmap.services.graph_service import check_base
    initial=s.scalar(select(Patch).where(Patch.id==patch_id,Patch.owner_id==owner))
    if initial is None:raise ApiFailure("NOT_FOUND","找不到候选",404)
    goal=owned_goal(s,owner,initial.goal_id,True)
    patch=s.scalar(select(Patch).where(Patch.id==patch_id).with_for_update().execution_options(populate_existing=True))
    if not dependencies or dependencies.trusted_identity.get("kind")!="human" or owner not in dependencies.authorized_user_ids:
        raise ApiFailure("FORBIDDEN","当前账号未被服务端授权人工复核",403)
    if patch.status!="proposed":raise ApiFailure("VERSION_CONFLICT","候选已经处理",409)
    check_base(goal,patch.data["base_goal_version"],patch.data["base_graph_version"])
    record=s.get(CandidateReviewRecord,patch.id)
    if not record:raise ApiFailure("NOT_FOUND","没有与此候选配对的复核材料",404)
    return patch,goal,record


def human_package(s,owner,patch_id,dependencies):
    import hashlib,json
    patch,goal,record=human_context(s,owner,patch_id,dependencies)
    modules()
    from skillsmap_algorithms.graph_evolution.review import export_review_package
    package=export_review_package(candidate_from_patch(patch,record),goal=goal_payload(goal),
        base_graph=current_graph(s,goal),materials=record.data["materials"],
        generation_identity=record.data["generation_identity"],attestation_key=dependencies.attestation_key)
    id=hashlib.sha256(json.dumps(package,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    record.data={**record.data,"human_package":package,"human_package_id":id}
    return dict(package_id=id,status=package["status"],reason=package["reason"],
        claims=package.get("claims",[]),materials=package.get("materials",[]),
        goal=package.get("goal",{}),base_graph=package.get("base_graph"))


def submit_human_review(s,owner,patch_id,body,dependencies):
    patch,goal,record=human_context(s,owner,patch_id,dependencies)
    if record.data.get("human_package_id")!=body["package_id"]:
        raise ApiFailure("VERSION_CONFLICT","待审包已变化，请重新获取",409)
    history=record.data.get("human_submissions",[])
    if len(history)>=120:raise ApiFailure("VALIDATION_FAILED","此候选复核历史已达上限，请创建新候选",422)
    modules()
    from skillsmap_algorithms.graph_evolution.review import submit_review_decisions
    try:
        pair=submit_review_decisions(record.data["human_package"],{"decisions":body["decisions"]},
            candidate=candidate_from_patch(patch,record),goal=goal_payload(goal),base_graph=current_graph(s,goal),
            materials=record.data["materials"],server_trusted_reviewer=dependencies.trusted_identity,
            generation_identity=record.data["generation_identity"],attestation_key=dependencies.attestation_key)
    except (ValueError,TypeError,KeyError):
        raise ApiFailure("VALIDATION_FAILED","复核决定、引用区间或签名待审包无效",422) from None
    now=timestamp()
    record.data={**record.data,"report":pair["review"],"appointed_human_reviewer_user_id":owner,"human_submissions":[*history,
        dict(submitted_at=now,package_id=body["package_id"],decisions=deepcopy(body["decisions"]),
             previous_report=deepcopy(record.data["report"]),report=deepcopy(pair["review"]))]}
    record.checked_at=now
    return public_summary(s,patch,goal,dependencies)

"""Private post-generation evidence. Browsers never supply reviewer identities/keys."""
from copy import deepcopy
from dataclasses import dataclass
from sqlalchemy import select
from skillsmap.core.errors import timestamp, ApiFailure
from skillsmap.models.entities import CandidateReviewRecord
from skillsmap.services.graph_service import goal_payload, current_graph
from skillsmap.integrations.ai_provider import TEXT_MODEL


@dataclass(frozen=True)
class ReviewDependencies:
    reviewer: object
    trusted_identity: dict
    attestation_key: bytes


def modules():
    from skillsmap.integrations.member_b_algorithm import _modules
    _modules()
    from skillsmap_algorithms.graph_evolution.review import review_candidate, validate_review_binding
    return review_candidate, validate_review_binding


def prepare_review(candidate, goal, graph, materials, mode, dependencies=None, generation_identity=None):
    review, _ = modules()
    generation = generation_identity or ({"provider_id":"glm", "model":TEXT_MODEL} if mode == "member_b_live"
                  else {"provider_id":mode, "model":"unresolved"})
    # Tavily results are summaries, even if they happen to contain a long quote.
    sources = [{**deepcopy(item), **({"read_status":"summary_only"} if mode == "member_b_live" else {})} for item in materials]
    data = dict(candidate=deepcopy(candidate), goal=deepcopy(goal), graph=deepcopy(graph), materials=sources,
                generation_identity=generation)
    data["report"] = review(candidate,goal=goal,base_graph=graph,materials=sources,
        reviewer=dependencies.reviewer if dependencies else None,
        trusted_reviewer=dependencies.trusted_identity if dependencies else None,
        generation_identity=generation,attestation_key=dependencies.attestation_key if dependencies else None)
    return data


def candidate_from_patch(patch, record):
    return {**{k:deepcopy(v) for k,v in patch.data.items() if k not in ("patch_id","status","created_at","review_summary")},
            "method_version":record.data["candidate"]["method_version"]}


def binding(session, patch, goal, dependencies):
    record = session.get(CandidateReviewRecord,patch.id)
    if record is None or dependencies is None:
        return record, {"status":"pending","authorized_for_publication":False}
    report = record.data.get("report", {})
    if report.get("status") == "pending" and report.get("integrity", {}).get("algorithm") == "none":
        return record, {"status":"pending","authorized_for_publication":False}
    _, validate = modules()
    data=record.data
    checked=validate(data["report"],candidate_from_patch(patch,record),goal=goal_payload(goal),
        base_graph=current_graph(session,goal),materials=data["materials"],
        trusted_reviewer=dependencies.trusted_identity,generation_identity=data["generation_identity"],
        attestation_key=dependencies.attestation_key)
    return record, checked


def public_summary(session, patch, goal, dependencies=None):
    record, checked = binding(session,patch,goal,dependencies)
    report=record.data["report"] if record else {}
    checks=report.get("checks",[])
    kind = dependencies.trusted_identity.get("kind", "unconfigured") if dependencies else "unconfigured"
    return dict(patch_id=patch.id,status=checked["status"],binding_valid=bool(checked.get("authorized_for_publication")),
        checked_at=record.checked_at if record else None,
        reviewer_kind=kind if kind in ("human","independent_model","simulated","rule") else "unconfigured",
        reviewer_configured=bool(dependencies),
        checks={key:sum(c.get("status")==key for c in checks) for key in ("passed","failed","pending")})


def patch_payload(session, patch, goal, dependencies=None):
    return {**deepcopy(patch.data), "review_summary":public_summary(session,patch,goal,dependencies)}


def ensure_publication(session, patch, goal, dependencies):
    _, checked=binding(session,patch,goal,dependencies)
    if not checked.get("authorized_for_publication"):
        raise ApiFailure("INVALID_GRAPH","候选没有与当前内容、版本和来源绑定的有效独立复核",409)


def store_review(session, owner, patch_id, data):
    record=CandidateReviewRecord(patch_id=patch_id,owner_id=owner,data=data,checked_at=timestamp())
    session.add(record)
    return record

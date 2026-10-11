"""Authorized human claim review; identity and signing key are server-owned."""
import hashlib
import json
from copy import deepcopy
from sqlalchemy import select
from skillsmap.core.errors import ApiFailure, timestamp
from skillsmap.models.entities import User, Patch, CandidateReviewRecord
from skillsmap.repositories.database import owned_goal
from skillsmap.services.graph_service import check_base, goal_payload, current_graph
from skillsmap.services.candidate_reviews import ReviewDependencies, candidate_from_patch, public_summary, modules


def dependencies_for(s, reviewer_id, settings):
    if settings is None or len(settings.human_review_key.encode()) < 32:
        raise ApiFailure("VALIDATION_FAILED", "尚未配置人工审核身份及服务端签名密钥")
    user=s.get(User,reviewer_id)
    if not user or user.username not in settings.human_review_users:
        raise ApiFailure("NOT_FOUND", "没有人工审核权限",404)
    identity=dict(reviewer_id="human:"+user.id,kind="human",method_version="manual-claims-v1",
        identity_source="server",independent_from_generator=True,
        independence_basis="server-authorized human reviewing model-generated claims; no automatic expert qualification")
    return ReviewDependencies(None,identity,settings.human_review_key.encode())


def record(s,owner,id):
    patch=s.scalar(select(Patch).where(Patch.id==id,Patch.owner_id==owner).with_for_update())
    if not patch:raise ApiFailure("NOT_FOUND","找不到候选",404)
    if patch.status!='proposed':raise ApiFailure("VERSION_CONFLICT","候选已经处理",409)
    row=s.get(CandidateReviewRecord,id)
    if row is None:raise ApiFailure("VALIDATION_FAILED","候选没有保存来源材料快照")
    goal=owned_goal(s,owner,patch.goal_id,True)
    check_base(goal,patch.data['base_goal_version'],patch.data['base_graph_version'])
    return patch,row,goal


def fingerprint(package):
    return hashlib.sha256(json.dumps(package,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def review_package(s,owner,id,settings):
    deps=dependencies_for(s,owner,settings)
    patch,row,goal=record(s,owner,id)
    generation=row.data.get('generation_identity') or {}
    if generation.get('model') in {None,'unresolved'} or row.data['candidate'].get('kind')=='manual':
        raise ApiFailure("VALIDATION_FAILED","无法证明与生成者独立；本人手动候选需另一位审核者")
    modules()
    from skillsmap_algorithms.graph_evolution.review import export_review_package
    package=export_review_package(candidate_from_patch(patch,row),goal=goal_payload(goal),base_graph=current_graph(s,goal),
        materials=row.data['materials'],generation_identity=generation,attestation_key=deps.attestation_key)
    return dict(package=package,package_fingerprint=fingerprint(package),base_goal_version=goal.goal_version,
        base_graph_version=goal.graph_version,reviewer_id=deps.trusted_identity['reviewer_id'])


def submit(s,owner,id,value,settings):
    deps=dependencies_for(s,owner,settings)
    exported=review_package(s,owner,id,settings)
    patch,row,goal=record(s,owner,id)
    check_base(goal,value['base_goal_version'],value['base_graph_version'])
    if exported['package_fingerprint']!=value['package_fingerprint']:
        raise ApiFailure("VERSION_CONFLICT","待审内容已变化，请重新读取待审包",409)
    from skillsmap_algorithms.graph_evolution.review import submit_review_decisions
    try:
        paired=submit_review_decisions(exported['package'],{'decisions':value['decisions']},
            candidate=candidate_from_patch(patch,row),goal=goal_payload(goal),base_graph=current_graph(s,goal),
            materials=row.data['materials'],server_trusted_reviewer=deps.trusted_identity,
            generation_identity=row.data['generation_identity'],attestation_key=deps.attestation_key)
    except ValueError:
        raise ApiFailure('VALIDATION_FAILED','待审包不可提交，请补齐正文、核对版本和逐条决定') from None
    report=paired['review']
    row.data={**deepcopy(row.data),'report':report,'human_reviewer_user_id':owner}
    row.checked_at=timestamp()
    return public_summary(s,patch,goal,deps,settings)


def supply_materials(s,owner,id,value,settings):
    dependencies_for(s,owner,settings)
    patch,row,goal=record(s,owner,id)
    check_base(goal,value['base_goal_version'],value['base_graph_version'])
    sources={x['source_id']:x for x in row.data['candidate']['sources']}
    if len({x['source_id'] for x in value['materials']})!=len(value['materials']):
        raise ApiFailure('VALIDATION_FAILED','来源正文ID不能重复')
    if any(x['source_id'] not in sources or not x['text'].strip() for x in value['materials']):
        raise ApiFailure('VALIDATION_FAILED','正文必须对应原候选中的实际来源ID')
    materials=[dict(source_ref=deepcopy(sources[x['source_id']]),text=x['text'],read_status='full') for x in value['materials']]
    # Input is an authorized operator's supplied snapshot, not a claim that the
    # server fetched or authenticated the external page. No URLs are fetched.
    data=deepcopy(row.data)
    history=data.get('material_history',[])
    if len(history)>=20:raise ApiFailure('VALIDATION_FAILED','材料修订达到20次上限')
    data['material_history']=[*history,dict(materials=data['materials'],report=data['report'],changed_at=timestamp())]
    data['materials']=materials
    from skillsmap.services.candidate_reviews import prepare_review
    pending=prepare_review(candidate_from_patch(patch,row),goal_payload(goal),current_graph(s,goal),materials,
        'manual_snapshot',generation_identity=data['generation_identity'])
    data['report']=pending['report'];data.pop('human_reviewer_user_id',None)
    data['material_snapshot_origin']='authorized_operator_supplied; external authenticity not automatically verified'
    row.data=data;row.checked_at=timestamp()
    return public_summary(s,patch,goal,None,settings)

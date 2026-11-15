import time
import logging
from threading import Event, Thread
from sqlalchemy import select, or_
from skillsmap.models.entities import Job, Patch, Goal
from skillsmap.integrations.algorithm_adapter import create_adapter
from skillsmap.core.config import Settings
from skillsmap.core.errors import ApiFailure, new_id, timestamp
from skillsmap.core.contracts import validate
from skillsmap.services.graph_service import apply_operations
from skillsmap.integrations.ai_provider import AIRequestCancelled


def cancel_job(session, owner, id):
    job = session.scalar(select(Job).where(Job.id == id, Job.owner_id == owner).with_for_update())
    if not job:
        raise ApiFailure("NOT_FOUND", "找不到任务", 404)
    if job.status == "cancelled":
        return job_payload(job)
    if job.status not in ("queued", "running"):
        raise ApiFailure("VERSION_CONFLICT", "任务已完成，请审阅或否决候选", 409)
    job.status, job.lease_until = "cancelled", 0
    job.error = None
    return job_payload(job)


class JobCancellation:
    def __init__(self, db, id, claim):
        self.db, self.id, self.claim = db, id, claim

    def is_set(self):
        with self.db.transaction() as session:
            job = session.get(Job, self.id)
            return not job or job.status != "running" or job.lease_token != self.claim

    def check(self):
        if self.is_set():
            raise AIRequestCancelled()

    def on_call(self, kind):
        # Count issued requests before network I/O, including a call stopped
        # while in flight. Cancellation can prevent only subsequent stages.
        with self.db.transaction() as session:
            job = session.scalar(select(Job).where(Job.id == self.id).with_for_update())
            if not job or job.status != "running" or job.lease_token != self.claim:
                raise AIRequestCancelled()
            counts = {"model":0, "search":0, **job.payload.get("calls_issued", {})}
            counts[kind] += 1
            payload = {**job.payload, "calls_issued":counts}
            if payload.get("execution"):
                payload["execution"] = {**payload["execution"], "model_calls":counts["model"]}
            job.payload = payload


def job_payload(job):
    result = dict(
        job_id=job.id,
        goal_id=job.goal_id,
        status=job.status,
        result_patch_id=job.result_patch_id,
        error=job.error,
        warnings=job.payload.get("result_warnings", []) if job.status in ("succeeded", "degraded") else [],
    )
    if job.payload.get("execution"):
        from skillsmap.integrations.execution_trace import public_execution
        result["execution"] = public_execution(job.payload["execution"])
    if job.payload.get('agent_automatic'):
        result['automatic']=True
        result['automatic_publication']=job.payload.get('automatic_publication','pending')
    return result


def renew_lease(db, id, claim, stop, interval=10):
    """Slow model requests must not be reclaimed while their worker is still alive."""
    while not stop.wait(interval):
        try:
            with db.transaction() as session:
                job = session.scalar(select(Job).where(Job.id == id).with_for_update())
                if not job or job.lease_token != claim or job.status != "running":
                    return
                job.lease_until = time.time() + 30
        except Exception as error:
            logging.getLogger(__name__).warning("Lease renewal failed (%s)", type(error).__name__)


def run_once(db, adapter=None, settings=None, review_dependencies=None):
    settings = settings or Settings.environment()
    now = time.time()
    claim = new_id()
    with db.transaction() as session:
        query = (
            select(Job)
            .where(
                or_(
                    Job.status == "queued",
                    (Job.status == "running") & (Job.lease_until < now),
                )
            )
            .order_by(Job.created_at)
            .with_for_update(skip_locked=True)
        )
        job = session.scalar(query.limit(1))
        if not job:
            return False
        job.status = "running"
        # WorkBuddy chat, vision, ordinary search and bounded graph repair all
        # share a finite request window. Keep the lease beyond it to avoid
        # duplicate calls while an already-issued proxy request is returning.
        job.lease_until = now + (180 if job.payload.get("algorithm_mode") == "member_b_live" else 30)
        job.lease_token = claim
        id = job.id
        payload = job.payload
    renewal_stop = Event()
    renewal = None
    selected = None
    try:
        # Mode is captured when queued; changing configuration cannot relabel old jobs.
        mode = payload.get("algorithm_mode", "mock")
        cancellation = JobCancellation(db, id, claim)
        cancellation.check()
        if payload.get('working_base_patch_id'):
            from skillsmap.services.agent_workspace import working_graph
            from skillsmap.services.graph_service import check_base
            with db.transaction() as session:
                goal = session.get(Goal, job.goal_id)
                check_base(goal, payload['goal']['goal_version'], payload['goal']['graph_version'])
                _, actual = working_graph(session, job.owner_id, goal)
                if actual != payload['working_base_patch_id']:
                    raise ApiFailure('VERSION_CONFLICT', '地图工作版本已变化，未执行旧修改', 409)
        from dataclasses import replace
        execution_settings = replace(settings, graph_search_enabled=bool(payload.get("search_allowed",settings.graph_search_enabled)) and payload.get("allow_search") is not False)
        if mode == "member_b_live":
            from skillsmap.integrations.ai_provider import AIRuntime
            runtime=AIRuntime(execution_settings)
            captured=payload.get("generation_provider")
            if captured!={"provider_id":runtime.provider_id,"model":runtime.text_model}:
                raise ApiFailure("JOB_FAILED","任务创建后模型配置已变化，请审查后重新发起",409,False,
                                 stage="admission",reason="not_configured")
        selected = adapter or create_adapter(mode, enable_mock=settings.enable_mock, settings=execution_settings, cancelled=cancellation, allow_search=payload.get("allow_search") is not False)
        wrapped = getattr(selected, "generation_provider", None)
        if getattr(wrapped, "trace", None):
            # Dependency-injected adapters must receive this claim's stop and
            # request observer too; never keep a previous/absent cancellation.
            wrapped.cancelled = cancellation
            runtime = getattr(wrapped.provider, "runtime", None)
            if mode == "member_b_live" and runtime:
                # The queued request's effective search authorization is already
                # captured in execution_settings. Native retrieval is a model turn.
                wrapped.trace.limit = wrapped.max_attempts + int(bool(getattr(wrapped.provider,'incremental_output',False))) + runtime.search_model_calls * int(runtime.settings.graph_search_enabled)
                selected.execution_guard = lambda: runtime.operation(
                    model_calls=wrapped.trace.limit, search_calls=1, cancelled=cancellation)
            def save_trace(execution):
                cancellation.check()
                with db.transaction() as session:
                    tracked = session.scalar(select(Job).where(Job.id == id).with_for_update())
                    if tracked.status != "running" or tracked.lease_token != claim:
                        raise AIRequestCancelled()
                    tracked.payload = {**tracked.payload, "execution":{
                        **execution, "model_calls": tracked.payload.get("calls_issued",{}).get("model",getattr(wrapped.provider,"calls_used",0))}}
            wrapped.trace.on_step = save_trace
        if mode == "member_b_live":
            renewal = Thread(target=renew_lease, args=(db, id, claim, renewal_stop), daemon=True)
            renewal.start()
        materials = []
        resolver = getattr(selected, "materials_resolver", None)
        if payload.get('agent_materials'):
            from copy import deepcopy
            selected.materials_resolver=lambda _:deepcopy(payload['agent_materials'])
            resolver=selected.materials_resolver
        if resolver:
            from copy import deepcopy
            def capture(snapshot):
                if getattr(wrapped, 'trace', None):wrapped.trace.record('search',1,'running')
                try:
                    value = resolver(snapshot)
                except ApiFailure as error:
                    if getattr(wrapped, 'trace', None):wrapped.trace.record('search',1,'failed',['source'],summary='资料检索暂未完成，继续构建地图。')
                    if error.stage != 'search' or error.reason not in ('invalid_output','timeout','network'):raise
                    with db.transaction() as session:
                        tracked=session.get(Job,id)
                        if tracked.status=='running' and tracked.lease_token==claim:
                            tracked.payload={**tracked.payload,'search_incomplete':True}
                    return []
                if getattr(wrapped, 'trace', None):wrapped.trace.record('search',1,'passed',summary=f'取得 {len(value)} 条资料')
                materials.extend(deepcopy(value))
                return value
            selected.materials_resolver = capture
        try:
            candidate = selected.propose(payload)
        finally:
            if resolver:
                selected.materials_resolver = resolver
        cancellation.check()
        validate(candidate, "PatchCandidate")
        if any(candidate["validation"][key] == "failed" for key in ("structural", "semantic")):
            raise ApiFailure("INVALID_GRAPH", "候选未通过结构或语义校验，当前地图保持不变")
        if (candidate["goal_id"] != payload["goal"]["goal_id"]
                or candidate["base_goal_version"] != payload["goal"]["goal_version"]
                or candidate["base_graph_version"] != (payload["graph"]["graph_version"] if payload["graph"] else 0)
                or candidate["kind"] != payload["kind"]):
            raise ApiFailure("INVALID_GRAPH", "候选与任务输入快照不一致")
        if payload.get('working_base_patch_id'):
            from types import SimpleNamespace
            from skillsmap.services.agent_workspace import rebase_working_candidate
            base = SimpleNamespace(id=payload['goal']['goal_id'], goal_version=payload['goal']['goal_version'], graph_version=payload['goal']['graph_version'])
            candidate = rebase_working_candidate(base, payload['formal_graph'], payload['graph'], candidate)
        from skillsmap.services.candidate_reviews import prepare_review, store_review
        identity = None
        if mode == "member_b_live":
            runtime = getattr(getattr(getattr(selected, "generation_provider", None), "provider", None), "runtime", None)
            if runtime:
                identity = {"provider_id":runtime.provider_id, "model":runtime.text_model}
        review_graph = payload.get('formal_graph') if payload.get('working_base_patch_id') else payload['graph']
        review_mode = "operator_supplied" if payload.get("allow_search") is False and not payload.get("agent_materials") else mode
        review_data = prepare_review(candidate,payload["goal"],review_graph,materials,review_mode,review_dependencies,identity,cancelled=cancellation)
        cancellation.check()
        automatic_plan=None;plan_error=None;plan_event_refs=[];plan_generation_basis=None
        if mode == 'member_b_live' and payload.get('agent_automatic') and not getattr(selected,'result_is_skeleton',False) and runtime:
            from skillsmap.services.agent_workspace import generate_learning_plan, ability_observations
            from skillsmap.models.entities import LearnerEvent
            from types import SimpleNamespace
            base=SimpleNamespace(id=payload['goal']['goal_id'],goal_version=payload['goal']['goal_version'],graph_version=payload['goal']['graph_version'])
            planned_graph=apply_operations(base,review_graph,candidate)
            with db.transaction() as session:
                from skillsmap.services.learning_algorithm_context import algorithm_context, _graph_content_fingerprint
                plan_goal=session.scalar(select(Goal).where(Goal.id==job.goal_id,Goal.owner_id==job.owner_id))
                draft_marker=payload.get('working_base_patch_id') or ('pending-'+job.id)
                basis_context=algorithm_context(session,job.owner_id,plan_goal,planned_graph,settings,
                    working_patch_id=draft_marker,lock_state=True)
                event_rows=list(session.scalars(select(LearnerEvent).where(LearnerEvent.owner_id==job.owner_id,LearnerEvent.goal_id==job.goal_id).order_by(LearnerEvent.recorded_at.desc(),LearnerEvent.id).limit(40)))
                events=[row.data for row in event_rows];plan_event_refs=[row.id for row in event_rows]
                observed_abilities=ability_observations(session,job.owner_id)
                plan_generation_basis={"components":basis_context["decision_basis_components"],
                    "graph_fingerprint":_graph_content_fingerprint(planned_graph)}
            # Graph planning/repairs plus two teaching roles have a finite budget.
            if getattr(wrapped,'trace',None):wrapped.trace.limit+=2;wrapped.trace.record('planning',1,'running')
            try:
                with runtime.operation(model_calls=2,search_calls=0,cancelled=cancellation):
                    from skillsmap.services.personal_memory import retrieve
                    query=' '.join([payload['goal']['spec']['title'],*[word for node in planned_graph['nodes'][:12]
                        for word in [node['title'],*node['scope']['coverage']]]])
                    with db.transaction() as session:memories=retrieve(session,job.owner_id,query,goal_id=job.goal_id)
                    automatic_plan=generate_learning_plan(runtime,payload['goal'],planned_graph,events,observations=memories,trace=getattr(wrapped,'trace',None))
                if getattr(wrapped,'trace',None):wrapped.trace.record('planning',1,'passed')
            except ApiFailure as error:
                plan_error=error.code
                if getattr(wrapped,'trace',None):wrapped.trace.record('planning',1,'failed',['provider'])
            cancellation.check()
        with db.transaction() as session:
            job = session.scalar(select(Job).where(Job.id == id).with_for_update())
            if job.lease_token != claim or job.status != "running":
                return True
            goal = session.get(Goal, job.goal_id)
            if payload.get('working_base_patch_id'):
                from skillsmap.services.agent_workspace import working_graph
                from skillsmap.services.graph_service import check_base
                goal = session.scalar(select(Goal).where(Goal.id == job.goal_id).with_for_update().execution_options(populate_existing=True))
                check_base(goal, payload['goal']['goal_version'], payload['goal']['graph_version'])
                _, actual = working_graph(session, job.owner_id, goal)
                if actual != payload['working_base_patch_id']:
                    raise ApiFailure('VERSION_CONFLICT', '地图工作版本已变化，保留当前地图', 409)
            # Validate against captured input, not a newer live graph. Accept enforces fresh versions.
            from types import SimpleNamespace

            base = SimpleNamespace(
                id=goal.id,
                goal_version=payload["goal"]["goal_version"],
                graph_version=(
                    payload["graph"]["graph_version"] if payload["graph"] else 0
                ),
            )
            apply_operations(base, review_graph, candidate)
            data = {k: v for k, v in candidate.items() if k != "method_version"}
            data.update(patch_id=new_id(), status="proposed", created_at=timestamp())
            validate(data, "GraphPatch")
            session.add(
                Patch(
                    id=data["patch_id"],
                    owner_id=job.owner_id,
                    goal_id=job.goal_id,
                    status="proposed",
                    data=data,
                )
            )
            session.flush()
            store_review(session,job.owner_id,data["patch_id"],review_data)
            degraded = getattr(selected, "result_is_skeleton", False)
            job.status = "degraded" if degraded else "succeeded"
            job.result_patch_id = data["patch_id"]
            job.error = selected.result_failure.body(id) if degraded else None
            job.lease_until = 0
            if getattr(wrapped, "trace", None):
                job.payload = {**job.payload, "execution":wrapped.trace.public(job.payload.get("calls_issued",{}).get("model",getattr(wrapped.provider,"calls_used",0)))}
            job.payload = {**job.payload, "result_warnings": candidate["warnings"],
                           "algorithm_method_version": candidate["method_version"]}
            if payload.get('working_base_patch_id'):
                from skillsmap.services.agent_workspace import graph_diff
                after=apply_operations(base,review_graph,candidate)
                job.payload={**job.payload,'working_round_operations':graph_diff(payload['graph'],after)}
            if job.payload.get('agent_automatic') and not degraded:
                from skillsmap.services.business import BusinessService
                from skillsmap.services.candidate_reviews import public_summary
                patch=session.get(Patch,data['patch_id'])
                summary=public_summary(session,patch,goal,review_dependencies)
                permitted=(not payload.get('working_base_patch_id') and (candidate['content_status']=='mock' and candidate['validation']['semantic']=='passed'
                           or summary['authorized_for_publication']))
                if permitted:
                    try:
                        with session.begin_nested():
                            BusinessService(settings,review_dependencies).decision(session,job.owner_id,patch.id,
                                dict(base_goal_version=payload['goal']['goal_version'],
                                     base_graph_version=(payload['graph'] or {}).get('graph_version',0),acknowledge_warnings=True),True)
                        job.payload={**job.payload,'automatic_publication':'published'}
                    except ApiFailure:
                        job.payload={**job.payload,'automatic_publication':'stale'}
                else:
                    job.payload={**job.payload,'automatic_publication':'pending'}
            if mode == "member_b_live" and getattr(selected, "generation_provider", None):
                wrapped = selected.generation_provider
                job.payload = {**job.payload, "model_execution": {
                    "model": wrapped.provider.runtime.text_model, "calls_used": wrapped.provider.calls_used,
                    "shape_valid_drafts": wrapped.successful_drafts,
                    "json_schema": False, "search_depth": "basic",
                    "last_error": wrapped.provider.last_error,
                }}
            if automatic_plan:
                from skillsmap.services.agent_workspace import attach_job_plan
                session.flush()
                try:
                    with session.begin_nested():
                        attached=attach_job_plan(session,job,goal,automatic_plan,plan_event_refs,
                            settings=settings,generation_basis=plan_generation_basis)
                    job.payload={**job.payload,'automatic_plan':'saved' if attached else 'stale'}
                except ApiFailure:
                    job.payload={**job.payload,'automatic_plan':'stale'}
            elif plan_error:
                job.payload={**job.payload,'automatic_plan':'failed','automatic_plan_error':plan_error}
    except AIRequestCancelled:
        # Cancel endpoint already committed the terminal state. A lost lease is
        # also not permission to mutate the new owner's job or save a late patch.
        pass
    except Exception as error:
        failure = (
            error
            if isinstance(error, ApiFailure)
            else ApiFailure("JOB_FAILED", "候选生成失败，请保留当前图并重试", 503, True)
        )
        with db.transaction() as session:
            job = session.scalar(select(Job).where(Job.id == id).with_for_update())
            if job.lease_token == claim and job.status == "running":
                job.status = "failed"
                job.error = failure.body(id)
                job.lease_until = 0
                wrapped = getattr(selected, "generation_provider", None)
                if getattr(wrapped, "trace", None):
                    job.payload = {**job.payload, "execution":wrapped.trace.public(job.payload.get("calls_issued",{}).get("model",getattr(wrapped.provider,"calls_used",0)))}
    finally:
        renewal_stop.set()
        if renewal:
            renewal.join(3)
    return True


def worker_loop(db, stop, settings=None, review_dependencies=None,agent_service=None):
    if agent_service is None:
        from skillsmap.services.agent_conversations import AgentConversationService
        from skillsmap.core.config import Settings
        agent_service=AgentConversationService(settings or Settings.environment(),db=db)
    while not stop.is_set():
        try:
            from skillsmap.services.agent_tasks import run_once as run_agent
            worked=run_agent(db,agent_service,stop)
            if not stop.is_set() and (settings is None or settings.algorithm_mode!='not_configured'):
                worked = run_once(db, settings=settings, review_dependencies=review_dependencies) or worked
        except Exception as error:
            logging.getLogger(__name__).warning(
                "Worker step failed (%s)", type(error).__name__
            )
            worked = False
        stop.wait(0.1 if worked else 0.5)

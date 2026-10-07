import time
import logging
from threading import Event, Thread
from sqlalchemy import select, or_
from skillsmap.models.entities import Job, Patch, Goal
from skillsmap.integrations.algorithm_adapter import create_adapter
from skillsmap.integrations.ai_provider import TEXT_MODEL
from skillsmap.core.config import Settings
from skillsmap.core.errors import ApiFailure, new_id, timestamp
from skillsmap.core.contracts import validate
from skillsmap.services.graph_service import apply_operations


def job_payload(job):
    return dict(
        job_id=job.id,
        goal_id=job.goal_id,
        status=job.status,
        result_patch_id=job.result_patch_id,
        error=job.error,
        warnings=job.payload.get("result_warnings", []) if job.status in ("succeeded", "degraded") else [],
    )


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


def run_once(db, adapter=None, settings=None):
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
        # A live job may spend 20s searching and up to 60s on GLM. Keep its
        # lease beyond that bounded request window to avoid duplicate calls.
        job.lease_until = now + (180 if job.payload.get("algorithm_mode") == "member_b_live" else 30)
        job.lease_token = claim
        id = job.id
        payload = job.payload
    renewal_stop = Event()
    renewal = None
    try:
        # Mode is captured when queued; changing configuration cannot relabel old jobs.
        mode = payload.get("algorithm_mode", "mock")
        selected = adapter or create_adapter(mode, enable_mock=settings.enable_mock, settings=settings)
        if mode in ("member_b_model", "member_b_live"):
            renewal = Thread(target=renew_lease, args=(db, id, claim, renewal_stop), daemon=True)
            renewal.start()
        candidate = selected.propose(payload)
        validate(candidate, "PatchCandidate")
        if any(candidate["validation"][key] == "failed" for key in ("structural", "semantic")):
            raise ApiFailure("INVALID_GRAPH", "候选未通过结构或语义校验，当前地图保持不变")
        if (candidate["goal_id"] != payload["goal"]["goal_id"]
                or candidate["base_goal_version"] != payload["goal"]["goal_version"]
                or candidate["base_graph_version"] != (payload["graph"]["graph_version"] if payload["graph"] else 0)
                or candidate["kind"] != payload["kind"]):
            raise ApiFailure("INVALID_GRAPH", "候选与任务输入快照不一致")
        with db.transaction() as session:
            job = session.scalar(select(Job).where(Job.id == id).with_for_update())
            if job.lease_token != claim or job.status != "running":
                return True
            goal = session.get(Goal, job.goal_id)
            # Validate against captured input, not a newer live graph. Accept enforces fresh versions.
            from types import SimpleNamespace

            base = SimpleNamespace(
                id=goal.id,
                goal_version=payload["goal"]["goal_version"],
                graph_version=(
                    payload["graph"]["graph_version"] if payload["graph"] else 0
                ),
            )
            apply_operations(base, payload["graph"], candidate)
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
            degraded = getattr(selected, "result_is_skeleton", False)
            job.status = "degraded" if degraded else "succeeded"
            job.result_patch_id = data["patch_id"]
            job.error = selected.result_failure.body(id) if degraded else None
            job.lease_until = 0
            job.payload = {**job.payload, "result_warnings": candidate["warnings"],
                           "algorithm_method_version": candidate["method_version"]}
            if mode == "member_b_model" and getattr(selected, "generation_provider", None):
                wrapped = selected.generation_provider
                provider = wrapped.provider
                job.payload = {**job.payload, "model_execution": {
                    "model": provider.config.model, "calls_used": provider.calls_used,
                    "shape_valid_drafts": wrapped.successful_drafts,
                    "json_schema": bool(provider.response_schemas),
                    "prompt_versions": provider.prompt_versions,
                }}
            if mode == "member_b_live" and getattr(selected, "generation_provider", None):
                wrapped = selected.generation_provider
                job.payload = {**job.payload, "model_execution": {
                    "model": TEXT_MODEL, "calls_used": wrapped.provider.calls_used,
                    "shape_valid_drafts": wrapped.successful_drafts,
                    "json_schema": False, "search_depth": "basic",
                    "last_error": wrapped.provider.last_error,
                }}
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
    finally:
        renewal_stop.set()
        if renewal:
            renewal.join(3)
    return True


def worker_loop(db, stop, settings=None):
    while not stop.is_set():
        try:
            worked = run_once(db, settings=settings)
        except Exception as error:
            logging.getLogger(__name__).warning(
                "Worker step failed (%s)", type(error).__name__
            )
            worked = False
        stop.wait(0.1 if worked else 0.5)

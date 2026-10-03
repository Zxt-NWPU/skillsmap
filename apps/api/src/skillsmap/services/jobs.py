import time
import logging
from sqlalchemy import select, or_
from skillsmap.models.entities import Job, Patch, Goal
from skillsmap.integrations.mock_algorithm import MockAlgorithmAdapter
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
        warnings=["演示算法"] if job.status == "succeeded" else [],
    )


def run_once(db, adapter=None):
    adapter = adapter or MockAlgorithmAdapter()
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
        job.lease_until = now + 30
        job.lease_token = claim
        id = job.id
        payload = job.payload
    try:
        candidate = adapter.propose(payload)
        validate(candidate, "PatchCandidate")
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
            job.status = "succeeded"
            job.result_patch_id = data["patch_id"]
            job.error = None
            job.lease_until = 0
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
    return True


def worker_loop(db, stop):
    while not stop.is_set():
        try:
            worked = run_once(db)
        except Exception as error:
            logging.getLogger(__name__).warning(
                "Worker step failed (%s)", type(error).__name__
            )
            worked = False
        stop.wait(0.1 if worked else 0.5)

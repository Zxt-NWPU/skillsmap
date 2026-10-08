import uuid
from datetime import datetime, timezone
from fastapi import Request
from fastapi.responses import JSONResponse


class ApiFailure(Exception):
    def __init__(
        self,
        code,
        message,
        status=422,
        retryable=False,
        goal_version=None,
        graph_version=None,
        *, stage=None, reason=None, retry_after_seconds=None,
    ):
        self.code = code
        self.message = message
        self.status = status
        self.retryable = retryable
        self.goal_version = goal_version
        self.graph_version = graph_version
        self.stage, self.reason = stage, reason
        self.retry_after_seconds = retry_after_seconds

    def body(self, request_id):
        result = dict(
            request_id=request_id,
            code=self.code,
            message=self.message,
            retryable=self.retryable,
            current_goal_version=self.goal_version,
            current_graph_version=self.graph_version,
        )
        for key in ("stage", "reason", "retry_after_seconds"):
            value = getattr(self, key)
            if value is not None:
                result[key] = value
        return result


def new_id():
    return str(uuid.uuid4())


def timestamp():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


async def failure_handler(request: Request, error: ApiFailure):
    return JSONResponse(
        error.body(getattr(request.state, "request_id", new_id())),
        status_code=error.status,
        headers={"Retry-After": str(error.retry_after_seconds)} if error.retry_after_seconds else None,
    )

"""Recognize structured upstream outages without exposing their response bodies."""
from skillsmap.core.errors import ApiFailure


def check_error(value, stage):
    error = value.get('error') if isinstance(value, dict) else None
    if not isinstance(error, dict):return
    code = error.get('code')
    kind = error.get('type')
    if ((type(code) is int and 500 <= code <= 599) or
        code in ('500','502','503','504','service_unavailable','server_error') or
        kind in ('overloaded_error','server_error','api_error','service_unavailable')):
        raise ApiFailure('JOB_FAILED','AI服务暂不可用，请稍后再试。',503,True,
                         stage=stage,reason='unavailable')

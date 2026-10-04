"""Explicit adapter selection; no automatic fallback to demo content."""

from skillsmap.core.errors import ApiFailure
from skillsmap.integrations.mock_algorithm import MockAlgorithmAdapter


def create_adapter(mode, *, enable_mock):
    if mode == "mock" and enable_mock:
        return MockAlgorithmAdapter()
    if mode == "member_b_offline":
        from skillsmap.integrations.member_b_algorithm import MemberBAlgorithmAdapter

        return MemberBAlgorithmAdapter()
    raise ApiFailure("JOB_FAILED", "算法模式未配置或当前环境禁止演示算法", 503)

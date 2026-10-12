"""Explicit adapter selection; no automatic fallback to demo content."""

from skillsmap.core.errors import ApiFailure
from skillsmap.integrations.mock_algorithm import MockAlgorithmAdapter


def create_adapter(mode, *, enable_mock, settings=None, cancelled=None, allow_search=True):
    if mode == "mock" and enable_mock:
        return MockAlgorithmAdapter()
    if mode == "member_b_offline":
        from skillsmap.integrations.member_b_algorithm import MemberBAlgorithmAdapter

        return MemberBAlgorithmAdapter()
    if mode == "member_b_model":
        from skillsmap.integrations.model_runtime import create_model_adapter

        return create_model_adapter(cancelled=cancelled)
    if mode == "member_b_live":
        from skillsmap.core.config import Settings
        from skillsmap.integrations.ai_provider import AIRuntime, GLMGraphProvider
        from skillsmap.integrations.member_b_algorithm import MemberBAlgorithmAdapter
        from skillsmap.integrations.model_runtime import ContractJSONProvider

        provider = GLMGraphProvider(AIRuntime(settings or Settings.environment()))
        if provider.runtime.provider_id == "workbuddy":
            from skillsmap.integrations.ai_provider import WorkBuddyGraphProvider
            provider = WorkBuddyGraphProvider(provider.runtime)
        wrapped = ContractJSONProvider(provider, cancelled=cancelled, max_attempts=provider.max_attempts)
        wrapped.trace.limit += provider.runtime.search_model_calls * int(allow_search and provider.runtime.settings.graph_search_enabled)
        resolver=provider.materials
        if not allow_search:
            resolver=lambda _: []
        return MemberBAlgorithmAdapter(generation_provider=wrapped,
                                       revision_provider=wrapped,
                                       clarification_provider=wrapped,
                                       materials_resolver=resolver,
                                       execution_guard=lambda: provider.runtime.operation(
                                           model_calls=provider.max_attempts + provider.runtime.search_model_calls * int(allow_search and provider.runtime.settings.graph_search_enabled),
                                           search_calls=1, cancelled=cancelled))
    raise ApiFailure("JOB_FAILED", "算法模式未配置或当前环境禁止演示算法", 503)

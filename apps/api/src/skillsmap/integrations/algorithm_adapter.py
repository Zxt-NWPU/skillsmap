"""Explicit adapter selection; no automatic fallback to demo content."""

from skillsmap.core.errors import ApiFailure
from skillsmap.integrations.mock_algorithm import MockAlgorithmAdapter


def create_adapter(mode, *, enable_mock, settings=None, cancelled=None, allow_search=True):
    if mode == "mock" and enable_mock:
        return MockAlgorithmAdapter()
    if mode == "member_b_offline":
        from skillsmap.integrations.member_b_algorithm import MemberBAlgorithmAdapter

        return MemberBAlgorithmAdapter()
    if mode == "member_b_live":
        from skillsmap.core.config import Settings
        from skillsmap.integrations.ai_provider import AIRuntime, WorkBuddyGraphProvider
        from skillsmap.integrations.member_b_algorithm import MemberBAlgorithmAdapter
        from skillsmap.integrations.model_runtime import ContractJSONProvider

        provider = WorkBuddyGraphProvider(AIRuntime(settings or Settings.environment()))
        wrapped = ContractJSONProvider(provider, cancelled=cancelled, max_attempts=provider.max_attempts)
        wrapped.trace.limit += provider.runtime.search_model_calls * int(provider.runtime.settings.graph_search_enabled)
        resolver=provider.materials
        if not allow_search:
            def resolver(_):
                from pathlib import Path
                import json
                from skillsmap.core.config import local_environment
                from skillsmap_algorithms.graph_generation.api import _read_materials
                path=local_environment().get('SKILLSMAP_SOURCE_MATERIALS_FILE')
                if not path:return []
                file=Path(path)
                if file.stat().st_size>1_048_576:raise ApiFailure('VALIDATION_FAILED','来源材料文件过大')
                values=json.loads(file.read_text(encoding='utf-8'))
                if not isinstance(values,list) or len(values)>20:raise ApiFailure('VALIDATION_FAILED','来源材料文件格式无效')
                return _read_materials(values)
        return MemberBAlgorithmAdapter(generation_provider=wrapped,
                                       revision_provider=wrapped,
                                       clarification_provider=wrapped,
                                       materials_resolver=resolver,
                                       execution_guard=lambda: provider.runtime.operation(
                                           model_calls=provider.max_attempts + provider.runtime.search_model_calls * int(provider.runtime.settings.graph_search_enabled),
                                           search_calls=int(allow_search and provider.runtime.settings.graph_search_enabled), cancelled=cancelled))
    if mode == "member_b_model":
        raise ApiFailure("JOB_FAILED", "旧通用模型适配器已停用；请选择 member_b_live 使用 WorkBuddy 本地代理", 503)
    raise ApiFailure("JOB_FAILED", "算法模式未配置或当前环境禁止演示算法", 503)

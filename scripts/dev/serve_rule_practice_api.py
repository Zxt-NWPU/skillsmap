"""Disposable rule-practice browser server on 8095; synthetic data and disabled AI."""
import copy
from pathlib import Path
import tempfile
import uvicorn
from skillsmap.api.application import create_app
from skillsmap.core.config import Settings
from skillsmap.core.errors import timestamp
from skillsmap.core.security import passwords
from skillsmap.integrations.ai_provider import AIRuntime
from skillsmap.models.entities import Base, User, Goal, GraphVersion, Patch
from skillsmap.services.rule_practice import algorithm


def blocked(*args, **kwargs):
    raise AssertionError("Local-rule browser checks must never call a model or search")


def main():
    AIRuntime.chat = blocked
    AIRuntime.search = blocked
    with tempfile.TemporaryDirectory(prefix="skillsmap-rule-browser-") as temp:
        app = create_app(Settings("sqlite:///" + (Path(temp) / "test.sqlite").as_posix(), run_worker=False, algorithm_adapter="member_b_offline"))
        Base.metadata.create_all(app.state.db.engine)
        scope = algorithm().get_public_checks("check-math-vector-dot")[0]["scope"]
        spec = dict(title="向量点积", domain="数学", purpose="计算向量点积", current_level="零基础", explanation_preference="举例", boundary=dict(included_topics=scope["coverage"], excluded_topics=[], target_depth="basic", notes="无排除项"))
        node = dict(node_id="rule-browser-node", title="向量点积", description="向量点积规则练习", kind="goal", scope=scope, evidence_refs=[])
        graph = dict(goal_id="rule-browser-goal", goal_version=1, graph_version=1, nodes=[node], edges=[], sources=[], content_status="source_missing", warnings=[])
        patch = dict(patch_id="rule-browser-patch", goal_id="rule-browser-goal", status="proposed", created_at=timestamp(), base_goal_version=1, base_graph_version=1, kind="manual", operations=[{"op": "update_node", "value": {**node, "description": "更清晰的点积说明"}}], sources=[], source_versions=[], node_mappings=[], reason="澄清说明", validation={"structural": "passed", "semantic": "pending", "issues": []}, content_status="source_missing", warnings=[], orphaned_node_ids=[])
        with app.state.db.transaction() as s:
            s.add(User(id="rule-browser-user", username="rule_browser", password_hash=passwords.hash("Synthetic-password-2026")))
            s.flush()
            s.add(Goal(id="rule-browser-goal", owner_id="rule-browser-user", goal_version=1, graph_version=1, spec=spec, status="confirmed", confirmed_at=timestamp(), created_at=timestamp()))
            s.flush()
            s.add(GraphVersion(id="rule-browser-goal:1", goal_id="rule-browser-goal", version=1, data=graph, created_at=timestamp()))
            s.add(Patch(id="rule-browser-patch", owner_id="rule-browser-user", goal_id="rule-browser-goal", status="proposed", data=patch))
        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=8095, log_level="warning"))
        @app.post("/__test__/shutdown")
        def shutdown():
            server.should_exit = True
            return {"stopping": True}
        print("Synthetic rule-practice test server listening on 127.0.0.1:8095", flush=True)
        server.run()


if __name__ == "__main__":
    main()

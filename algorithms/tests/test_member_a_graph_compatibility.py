"""Call A's real adapter with synthetic payloads to check B compatibility."""

from copy import deepcopy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
API_SOURCE = str(ROOT / "apps" / "api" / "src")
if API_SOURCE not in sys.path:
    sys.path.insert(0, API_SOURCE)

from skillsmap.core.contracts import validate
from skillsmap.core.errors import ApiFailure
from skillsmap.integrations.member_b_algorithm import MemberBAlgorithmAdapter


GOAL_ID = "00000000-0000-0000-0000-000000000001"
SPEC = {
    "title": "做一个社团报名网页",
    "domain": "网页应用",
    "purpose": "供社团成员提交报名信息；验收条件为测试报名成功后显示确认页。",
    "current_level": "会 HTML",
    "explanation_preference": "步骤加示例",
    "boundary": {
        "included_topics": ["报名表单", "字段校验"],
        "excluded_topics": ["在线支付"],
        "target_depth": "application",
        "notes": "无排除项之外的内容；验收条件：测试报名可提交。",
    },
}


def make_node(node_id, title, *, kind="goal", depth="application", coverage=None, context="网页应用"):
    return {
        "node_id": node_id,
        "title": title,
        "description": "合成 adapter 兼容测试节点",
        "kind": kind,
        "scope": {
            "capability_id": None,
            "coverage": coverage or [title],
            "depth": depth,
            "context": context,
        },
        "evidence_refs": [],
    }


def make_graph(version=1, *, include_later=False):
    nodes = [
        make_node("n-goal", SPEC["title"]),
        make_node("n-form", "报名表单", kind="topic", depth="basic",
                  coverage=["报名表单", "字段校验"], context="社团报名网页"),
        make_node("n-detail", "表单字段", kind="detail", depth="basic",
                  coverage=["报名表单字段"], context="网页表单"),
    ]
    edges = [
        {
            "edge_id": "e-goal-form",
            "source_id": "n-goal",
            "target_id": "n-form",
            "relation": "composition",
            "requirement": "required",
            "prerequisite_group": None,
            "evidence_refs": [],
        },
        {
            "edge_id": "e-form-detail",
            "source_id": "n-form",
            "target_id": "n-detail",
            "relation": "composition",
            "requirement": "required",
            "prerequisite_group": None,
            "evidence_refs": [],
        },
    ]
    if include_later:
        nodes.append(make_node("n-later", "报名表单字段进阶", kind="topic", depth="basic",
                               coverage=["报名表单字段进阶"], context="网页表单"))
        edges.append({
            "edge_id": "e-later",
            "source_id": "n-goal",
            "target_id": "n-later",
            "relation": "composition",
            "requirement": "required",
            "prerequisite_group": None,
            "evidence_refs": [],
        })
    return {
        "goal_id": GOAL_ID,
        "goal_version": 2,
        "graph_version": version,
        "nodes": nodes,
        "edges": edges,
        "sources": [],
        "content_status": "source_missing",
        "warnings": ["合成 adapter 测试图"],
    }


def make_payload(kind, graph=None):
    graph_version = graph["graph_version"] if graph else 0
    return {
        "goal": {
            "goal_id": GOAL_ID,
            "goal_version": 2,
            "graph_version": graph_version,
            "spec": deepcopy(SPEC),
            "status": "confirmed",
            "confirmed_at": "2026-10-05T00:00:00Z",
        },
        "graph": deepcopy(graph),
        "kind": kind,
        "node_id": "n-goal" if graph else None,
        "instruction": "按目标生成候选" if kind == "initial" else "报名表单字段校验",
        "algorithm_mode": "member_b_offline",
    }


class MemberARealAdapterCompatibilityTests(unittest.TestCase):
    def setUp(self):
        self.adapter = MemberBAlgorithmAdapter()

    def test_actual_initial_call_returns_contract_valid_pending_skeleton(self):
        payload = make_payload("initial")
        before = deepcopy(payload)
        candidate = self.adapter.propose(payload)
        validate(candidate, "PatchCandidate")
        self.assertEqual(payload, before)
        self.assertEqual(candidate["content_status"], "source_missing")
        self.assertEqual(candidate["validation"]["semantic"], "pending")

    def test_actual_expand_call_without_revision_provider_is_unavailable(self):
        payload = make_payload("expand", make_graph())
        before = deepcopy(payload)
        with self.assertRaises(ApiFailure) as raised:
            self.adapter.propose(payload)
        self.assertEqual(raised.exception.code, "SOURCE_INSUFFICIENT")
        self.assertEqual(payload, before)

    def test_actual_manual_call_returns_pending_contract_valid_preview(self):
        payload = make_payload("manual", make_graph())
        before = deepcopy(payload)
        candidate = self.adapter.propose(payload)
        validate(candidate, "PatchCandidate")
        self.assertEqual(payload, before)
        self.assertEqual(candidate["kind"], "manual")
        self.assertEqual(candidate["validation"]["semantic"], "pending")

    def test_actual_rollback_call_accepts_a_source_version_inside_a(self):
        current = make_graph(2, include_later=True)
        historical = make_graph(1)
        historical["goal_version"] = 1
        payload = make_payload("rollback", current)
        payload["target_graph"] = historical
        before = deepcopy(payload)
        candidate = self.adapter.propose(payload)
        validate(candidate, "PatchCandidate")
        self.assertEqual(payload, before)
        self.assertEqual(candidate["kind"], "rollback")
        self.assertEqual(
            candidate["source_versions"],
            [{"goal_id": GOAL_ID, "goal_version": 1, "graph_version": 1}],
        )
        self.assertEqual(candidate["validation"]["semantic"], "pending")

    def test_actual_internal_clarification_call_remains_callable_and_incomplete(self):
        payload = {"message": "学大模型"}
        before = deepcopy(payload)
        result = self.adapter.clarify(payload)
        validate(result, "Clarification")
        self.assertEqual(payload, before)
        self.assertFalse(result["ready_to_confirm"])
        self.assertIsNone(result["suggested_spec"])
        self.assertTrue(result["questions"])


if __name__ == "__main__":
    unittest.main()

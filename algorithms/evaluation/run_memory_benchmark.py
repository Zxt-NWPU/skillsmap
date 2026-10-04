"""Deterministic scope-memory comparison over the authored synthetic fixtures.

This is a behavioral audit, not a learner-prediction benchmark. It uses the
real evidence ledger and small, explicit reference implementations for the two
comparison policies. No synthetic case is treated as a ground-truth label.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "algorithms" / "src"))

from skillsmap_algorithms.learner_modeling.api import build_learner_state  # noqa: E402


FIXTURE = ROOT / "data" / "fixtures" / "member-b-memory-cases.json"
REPORT = ROOT / "docs" / "算法设计" / "能力记忆对照报告.md"
CUTOFF = "2026-10-04T12:00:00Z"


def _event(
    event_id: str,
    *,
    goal_id: str,
    capability_id: str,
    coverage: list[str],
    depth: str = "basic",
    kind: str = "assessment",
    assessment: dict[str, Any] | None = None,
    supersedes_event_id: str | None = None,
    node_id: str = "node-a",
    graph_version: int = 2,
) -> dict[str, Any]:
    return {
        "event_id": event_id,
        "goal_id": goal_id,
        "node_id": node_id,
        "scope": {
            "capability_id": capability_id,
            "coverage": coverage,
            "depth": depth,
            "context": "synthetic memory audit probe",
        },
        "kind": kind,
        "assessment": assessment,
        "supersedes_event_id": supersedes_event_id,
        "occurred_at": "2026-10-04T09:00:00Z",
        "recorded_at": "2026-10-04T10:00:00Z",
        "graph_version": graph_version,
    }


def _node(node_id: str, goal_id: str, capability_id: str, coverage: list[str], depth: str = "basic", *, title: str | None = None, parent_titles: list[str] | None = None) -> dict[str, Any]:
    return {
        "node_id": node_id,
        "goal_id": goal_id,
        "title": title or node_id,
        "parent_titles": parent_titles or [],
        "scope": {
            "capability_id": capability_id,
            "coverage": coverage,
            "depth": depth,
            "context": "synthetic target",
        },
    }


def _per_goal_match(event: dict[str, Any], target: dict[str, Any]) -> bool:
    evidence_scope, target_scope = event["scope"], target["scope"]
    return (
        event["goal_id"] == target["goal_id"]
        and evidence_scope["capability_id"] == target_scope["capability_id"]
        and set(evidence_scope["coverage"]) == set(target_scope["coverage"])
        and evidence_scope["depth"] == target_scope["depth"]
    )


def _checkbox_match(checked_titles: set[str], target: dict[str, Any]) -> bool:
    """Model a global title checkbox with checked-parent inheritance."""
    titles = {target.get("title"), *target.get("parent_titles", [])}
    return bool(checked_titles.intersection(title for title in titles if isinstance(title, str)))


def _ledger(events: list[dict[str, Any]], nodes: list[dict[str, Any]], *, containment: dict[str, list[str]] | None = None) -> dict[str, Any]:
    context: dict[str, Any] = {
        "authorized_events": events,
        "current_graph": {"version": 1, "nodes": nodes},
        "history_cutoff": CUTOFF,
        "trusted_event_ids": [
            event["event_id"] for event in events
            if isinstance(event.get("assessment"), dict)
            and event["assessment"].get("result") in {"passed", "failed"}
            and event["assessment"].get("independence") == "independent"
        ],
    }
    if containment:
        context["scope_map"] = {"coverage_contains": containment}
    return build_learner_state(context)


def _target_refs(state: dict[str, Any]) -> list[list[str]]:
    return [target["event_refs"] for target in state["current_graph_targets"]]


def run_benchmark() -> dict[str, Any]:
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    if fixture.get("source_kind") != "hand_written_simulated":
        raise ValueError("expected the repository-authored synthetic memory fixture")
    cases = fixture.get("cases")
    if not isinstance(cases, list) or not cases or any(case.get("synthetic") is not True for case in cases):
        raise ValueError("every memory fixture case must remain explicitly synthetic")
    fixture_ids = {case.get("case_id") for case in cases}

    # Parent self-report: the ledger is intentionally denied child expansion,
    # even when a containment map is provided.
    parent = _event("parent-report", goal_id="g1", capability_id="web-js", coverage=["JavaScript"], depth="unspecified", kind="self_report")
    child = _node("dom-child", "g1", "web-js", ["DOM selection"], title="DOM selection", parent_titles=["JavaScript"])
    ledger_parent_spread = bool(_target_refs(_ledger(
        [parent], [child], containment={"JavaScript": ["DOM selection", "event binding"]}
    ))[0])

    # Same display title across domains must not create identity equivalence.
    browser = _event("browser-state", goal_id="g1", capability_id="browser-state", coverage=["state"])
    physics_target = _node("physics-state", "g2", "physics-state", ["state"], title="state")
    ledger_title_collision = bool(_target_refs(_ledger([browser], [physics_target]))[0])

    # A basic result cannot establish an otherwise identical deep target.
    basic = _event("basic-loop", goal_id="g1", capability_id="python-loops", coverage=["for-loop"], depth="basic")
    deep_target = _node("deep-loop", "g1", "python-loops", ["for-loop"], depth="deep", title="for-loop")
    ledger_depth_migration = bool(_target_refs(_ledger([basic], [deep_target]))[0])

    # One exact event may be cited by two goals, while remaining one ledger row.
    shared = _event(
        "shared-label-check", goal_id="g1", capability_id="web-html-form", coverage=["form-labels"],
        assessment={"result": "passed", "grading_mode": "deterministic", "independence": "independent"},
    )
    two_goals = [
        _node("labels-static-page", "g1", "web-html-form", ["form-labels"], title="form-labels"),
        _node("labels-react-form", "g2", "web-html-form", ["form-labels"], title="form-labels"),
    ]
    ledger_shared_state = _ledger([shared, dict(shared)], two_goals)
    ledger_shared_refs = _target_refs(ledger_shared_state)
    ledger_shared_rows = len(ledger_shared_state["event_ledger"])

    # Supersession and graph rollback keep immutable event records.
    old = _event(
        "old-grid-pass", goal_id="g1", capability_id="web-grid", coverage=["two-columns"],
        assessment={"result": "passed", "grading_mode": "deterministic", "independence": "independent"},
        graph_version=3,
    )
    correction = _event(
        "corrected-grid-pass", goal_id="g1", capability_id="web-grid", coverage=["two-columns"],
        kind="self_report", supersedes_event_id="old-grid-pass", graph_version=4,
    )
    corrected = _ledger([old, correction], [_node("restored-grid", "g1", "web-grid", ["two-columns"])])
    correction_rows = len(corrected["event_ledger"])
    old_is_retained_and_inactive = any(
        item["event_id"] == "old-grid-pass" and item["effective"] is False
        for item in corrected["event_ledger"]
    )
    rollback = _ledger([shared], [two_goals[0]])
    rollback_keeps_event = any(item["event_id"] == "shared-label-check" for item in rollback["event_ledger"])
    ledger_invariants = {
        "parent self-report does not spread": not ledger_parent_spread,
        "same-title cross-domain evidence stays separate": not ledger_title_collision,
        "basic evidence does not migrate to deep scope": not ledger_depth_migration,
        "one event is reused by both exact-scope targets": ledger_shared_refs == [["shared-label-check"], ["shared-label-check"]],
        "reused event is stored once": ledger_shared_rows == 1,
        "correction retains and deactivates old event": correction_rows == 2 and old_is_retained_and_inactive,
        "graph rollback preserves learning event": rollback_keeps_event,
    }
    if not all(ledger_invariants.values()):
        failed = [name for name, passed in ledger_invariants.items() if not passed]
        raise AssertionError(f"scope ledger behavioral invariant failed: {failed}")

    # Baseline policies are deliberately small and their semantics are stated in
    # the report: per-goal exact records, or one title-keyed inherited checkbox.
    checked_parent = _checkbox_match({"JavaScript"}, child)
    checked_title_collision = _checkbox_match({"state"}, physics_target)
    checked_deep_title = _checkbox_match({"for-loop"}, deep_target)
    per_goal_cross_goal_reuse = sum(
        _per_goal_match(shared, node) and node["goal_id"] != shared["goal_id"]
        for node in two_goals
    )
    checkbox_cross_goal_reuse = sum(_checkbox_match({"form-labels"}, node) for node in two_goals)
    per_goal_event_copies = sum(1 for _node_item in two_goals if shared["event_id"])
    per_goal_history = [old, correction]
    per_goal_graph_history = [shared]
    strategies = {
        "per_goal_records": {
            "wrong_scope_migrations": int(_per_goal_match(browser, physics_target)) + int(_per_goal_match(basic, deep_target)),
            "parent_child_expansions": int(_per_goal_match(parent, child)),
            "basic_to_deep_migrations": int(_per_goal_match(basic, deep_target)),
            "cross_goal_exact_scope_reuse_targets": per_goal_cross_goal_reuse,
            "same_source_event_rows_across_two_goals": per_goal_event_copies,
            "correction_history_rows": len(per_goal_history),
            "rollback_event_retained": any(item["event_id"] == shared["event_id"] for item in per_goal_graph_history),
        },
        "shared_checkbox": {
            "wrong_scope_migrations": int(checked_title_collision) + int(checked_deep_title),
            "parent_child_expansions": int(checked_parent),
            "basic_to_deep_migrations": int(checked_deep_title),
            "cross_goal_exact_scope_reuse_targets": checkbox_cross_goal_reuse,
            "same_source_event_rows_across_two_goals": None,
            "correction_history_rows": 0,
            "rollback_event_retained": False,
        },
        "scope_evidence_ledger": {
            "wrong_scope_migrations": int(ledger_title_collision) + int(ledger_depth_migration),
            "parent_child_expansions": int(ledger_parent_spread),
            "basic_to_deep_migrations": int(ledger_depth_migration),
            "cross_goal_exact_scope_reuse_targets": sum(bool(refs) for refs in ledger_shared_refs),
            "same_source_event_rows_across_two_goals": ledger_shared_rows,
            "shared_target_event_refs": sum(len(refs) for refs in ledger_shared_refs),
            "correction_history_rows": correction_rows,
            "superseded_event_retained_inactive": old_is_retained_and_inactive,
            "rollback_event_retained": rollback_keeps_event,
        },
    }
    expected = {
        "memory-broad-self-report", "memory-local-independent-check", "memory-helped-success",
        "memory-cross-goal-narrow-transfer", "memory-same-title-cross-domain",
        "memory-decline-check-keep-route", "memory-later-correction",
        "memory-graph-rollback-preserves-evidence",
    }
    if not expected.issubset(fixture_ids):
        raise ValueError(f"fixture missing required cases: {sorted(expected - fixture_ids)}")

    return {
        "fixture_id": fixture.get("dataset_id"),
        "fixture_source_kind": fixture.get("source_kind"),
        "fixture_cases_included": len(cases),
        "fixture_review_status": sorted({case.get("review_status") for case in cases}),
        "synthetic_probes": 7,
        "ledger_invariants": ledger_invariants,
        "strategies": strategies,
        "interpretation": "behavioral audit only; no predictive accuracy or learner mastery claim",
    }


def render_report(result: dict[str, Any]) -> str:
    strategies = result["strategies"]
    rows = [
        ("错范围迁移（跨域同名 + basic→deep）", "wrong_scope_migrations", "0", "2", "0"),
        ("父节点自述扩散到子节点", "parent_child_expansions", "0", "1", "0"),
        ("精确范围跨目标复用数（2 个目标）", "cross_goal_exact_scope_reuse_targets", "0", "2", "2"),
        ("同一来源事件在两个目标的存储行数", "same_source_event_rows_across_two_goals", "2", "不可审计", "1"),
        ("更正后保留的历史事件行数", "correction_history_rows", "2", "0", "2"),
        ("图回退后原学习事件保留", "rollback_event_retained", "是", "否", "是"),
    ]
    lines = [
        "# 能力记忆策略对照报告",
        "",
        f"- 夹具：`{result['fixture_id']}`（{result['fixture_source_kind']}），{result['fixture_cases_included']} 个手写模拟案例全部作为覆盖约束输入。",
        f"- 案例审核状态：{', '.join(result['fixture_review_status'])}。",
        f"- 行为探针：{result['synthetic_probes']} 项；本报告是规则行为审计，不是预测准确率评测。",
        "- BKT 未参与策略排序；它仍是默认关闭、未校准的可选基线。",
        "",
        "## 结果",
        "",
        "| 检查项 | 每目标独立记录 | 简单共享勾选 | 当前范围证据账本 |",
        "|---|---:|---:|---:|",
    ]
    for label, key, per_goal_value, checkbox_value, ledger_value in rows:
        if key == "wrong_scope_migrations":
            values = (per_goal_value, checkbox_value, str(strategies["scope_evidence_ledger"][key]))
        elif key == "parent_child_expansions":
            values = (per_goal_value, checkbox_value, str(strategies["scope_evidence_ledger"][key]))
        elif key == "cross_goal_exact_scope_reuse_targets":
            values = (per_goal_value, checkbox_value, str(strategies["scope_evidence_ledger"][key]))
        elif key == "same_source_event_rows_across_two_goals":
            values = (per_goal_value, checkbox_value, str(strategies["scope_evidence_ledger"][key]))
        elif key == "correction_history_rows":
            values = (per_goal_value, checkbox_value, str(strategies["scope_evidence_ledger"][key]))
        else:
            values = (per_goal_value, checkbox_value, "是" if strategies["scope_evidence_ledger"][key] else "否")
        lines.append(f"| {label} | {values[0]} | {values[1]} | {values[2]} |")
    lines.extend([
        "",
        "## 基线定义与解释",
        "",
        "- **每目标独立记录**：以目标为边界，要求能力身份、覆盖和深度完全匹配；不会跨目标复用。为比较重复计数，目标导入时各存一条来源事件副本；保留追加历史。",
        "- **简单共享勾选**：以显示标题为全局键，父项勾选可沿树传播到子项；新状态覆盖旧状态，不保存事件来源、范围、帮助或历史。相同标题因此可跨领域碰撞；重复来源无法审计，故表中写“不可审计”。",
        "- **当前范围证据账本**：通过真实 `build_learner_state` 运行；只按稳定能力身份、精确/显式映射覆盖和深度匹配；自述不经父子包含映射扩展；跨目标只引用同一个 `event_id`；更正保留旧事件并标记失效，图版本变化不删除学习事件。",
        "",
        "## 可复核的账本输出",
        "",
        f"- 同一标签证据对应 {strategies['scope_evidence_ledger']['shared_target_event_refs']} 个目标引用；账本原始事件行数为 {strategies['scope_evidence_ledger']['same_source_event_rows_across_two_goals']}。",
        f"- 更正链有 {strategies['scope_evidence_ledger']['correction_history_rows']} 行，旧事件仍在账本且 `effective=false`：{strategies['scope_evidence_ledger']['superseded_event_retained_inactive']}。",
        f"- 图版本从事件的 2 回退到 1 后，账本仍保留来源事件：{strategies['scope_evidence_ledger']['rollback_event_retained']}。",
        "- 每目标记录和共享勾选的数字是上述明确定义的参照基线结果；它们不代表外部系统或真实用户数据。",
        "",
        "## 限制",
        "",
        "夹具标注为手写模拟且待专家复核。探针只验证范围迁移、去重、历史留存等规则约束；没有独立后测标签、用户/题族切分和真实事件轨迹，因此不计算能力预测准确率，也不据此声称哪种模型更能预测学习结果。",
        "",
    ])
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write-report", action="store_true", help="write the Markdown comparison report")
    args = parser.parse_args()
    result = run_benchmark()
    if args.write_report:
        REPORT.write_text(render_report(result), encoding="utf-8")
        print(f"wrote {REPORT.relative_to(ROOT)}")
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

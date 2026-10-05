"""Opt-in local/model connectivity smoke with a synthetic goal, never account data."""
import json
import os
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "apps/api/src"))
from skillsmap.integrations.algorithm_adapter import create_adapter


def main():
    if os.getenv("SKILLSMAP_MODEL_ENABLED") != "1":
        raise SystemExit("Set SKILLSMAP_MODEL_ENABLED=1 explicitly before this live test.")
    adapter = create_adapter("member_b_model", enable_mock=False)
    provider = adapter.generation_provider.provider
    start = time.monotonic()
    try:
        result = adapter.propose({"goal": {
            "goal_id": "synthetic-model-goal", "goal_version": 1, "graph_version": 0,
            "status": "confirmed", "confirmed_at": "2026-10-05T00:00:00Z",
            "spec": {"title": "理解 Python 列表", "domain": "Python", "purpose": "写列表遍历示例",
                     "current_level": "会变量", "explanation_preference": "示例",
                     "boundary": {"included_topics": ["列表"], "excluded_topics": ["模型训练"],
                                  "target_depth": "basic", "notes": "只覆盖列表"}}},
            "graph": None, "kind": "initial", "node_id": None, "instruction": "生成简短候选；无资料时留空来源和引用。"})
        genuine = adapter.generation_provider.successful_drafts > 0
        print(json.dumps({"model": provider.config.model, "seconds": round(time.monotonic() - start, 2),
                          "calls": provider.calls_used, "model_candidate": genuine,
                          "validation": result["validation"], "content_status": result["content_status"],
                          "operations": len(result["operations"]), "warnings": result["warnings"]}, ensure_ascii=False))
        if not genuine or result["validation"]["structural"] != "passed":
            raise SystemExit(1)
    except Exception as error:
        # Do not print raw HTTP responses, exception strings, credentials or user material.
        print(json.dumps({"failed": type(error).__name__, "calls": provider.calls_used,
                          "seconds": round(time.monotonic() - start, 2)}))
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()

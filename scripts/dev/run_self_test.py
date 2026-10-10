"""Serve the persistent live self-test profile; startup makes no AI requests."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "apps/api/src"))
sys.path.insert(0, str(ROOT / "algorithms/src"))

if __name__ == "__main__":
    import uvicorn

    uvicorn.run("skillsmap.self_test:create_self_test_app", factory=True,
                host="127.0.0.1", port=8000)

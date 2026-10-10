"""Start the isolated, persistent local experience API without loading credentials."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "apps/api/src"))

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "skillsmap.experience:create_experience_app",
        factory=True,
        host="127.0.0.1",
        port=8000,
    )

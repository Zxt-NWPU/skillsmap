"""Test bootstrap for the source-layout algorithm package and evaluation helpers."""

import sys
from pathlib import Path

_ALGORITHMS_ROOT = Path(__file__).resolve().parents[1]
for _path in (str(_ALGORITHMS_ROOT), str(_ALGORITHMS_ROOT / "src")):
    if _path not in sys.path:
        sys.path.insert(0, _path)

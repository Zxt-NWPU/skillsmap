"""Run the offline algorithm suite without a shell-specific PYTHONPATH."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / p) for p in ('algorithms/src', 'apps/api/src', '.')]

if __name__ == '__main__':
    suite = unittest.defaultTestLoader.discover(str(ROOT / 'algorithms/tests'))
    if not suite.countTestCases():
        raise SystemExit('No algorithm tests found')
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    raise SystemExit(not result.wasSuccessful())

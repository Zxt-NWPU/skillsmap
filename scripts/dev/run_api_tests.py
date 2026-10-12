"""Run isolated API tests. Optional cheaper password hashing applies to tests only."""
import argparse
from contextlib import ExitStack
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/p) for p in ('apps/api/src','apps/api/tests','algorithms/src','.')]

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fast-passwords',action='store_true',help='Use real Argon2 with lower work factors for synthetic accounts; never changes server settings')
    parser.add_argument('--pattern',default='test_*.py')
    args=parser.parse_args()
    with ExitStack() as stack:
        if args.fast_passwords:
            from argon2 import PasswordHasher
            hasher=PasswordHasher(time_cost=1,memory_cost=1024,parallelism=1)
            stack.enter_context(patch('skillsmap.core.security.passwords',hasher))
            stack.enter_context(patch('skillsmap.api.application.passwords',hasher))
        suite=unittest.defaultTestLoader.discover(str(ROOT/'apps/api/tests'),pattern=args.pattern)
        if not suite.countTestCases():raise SystemExit('No tests found; an empty run cannot pass')
        result=unittest.TextTestRunner(verbosity=1).run(suite)
    return int(not result.wasSuccessful())

if __name__=='__main__':raise SystemExit(main())

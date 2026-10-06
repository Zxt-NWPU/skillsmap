"""Real PostgreSQL self-report transactions in an owned disposable schema."""
from concurrent.futures import ThreadPoolExecutor
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'apps/api/tests'))
from test_self_reports import SelfReportCases
from test_business_api import PostgresFixture

class PostgresSelfReportTests(SelfReportCases,PostgresFixture):
    def setUp(self): self.initialize(self.url)
    def tearDown(self): pass  # initialize registers cleanups, including the client.

    def test_concurrent_corrections_allow_only_one_success(self):
        old = self.report()
        body = {**self.body,'supersedes_event_id':old['event_id']}
        with ThreadPoolExecutor(max_workers=2) as executor:
            responses = list(executor.map(lambda _: self.write('/learner-events',body),range(2)))
        self.assertEqual(sorted(r.status_code for r in responses),[201,409])
        self.assertEqual(len(self.records()),2)

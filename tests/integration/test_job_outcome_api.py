"""Public job recovery cases on a migrated dedicated PostgreSQL test schema."""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'apps/api/tests'))
from test_job_outcomes import JobOutcomeCases
from test_business_api import PostgresFixture


class PostgresJobOutcomeTests(JobOutcomeCases, PostgresFixture):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.initialize(self.url, directory.name)

    def tearDown(self):
        # initialize() owns client/engine cleanup; no Base.metadata.create_all.
        pass

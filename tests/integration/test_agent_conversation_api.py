"""Synthetic Agent workflows against an isolated migrated PostgreSQL schema."""
import sys
import tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'apps/api/tests'))
import test_agent_conversations as agent_cases
from test_business_api import PostgresFixture


class PostgresAgentConversationTests(agent_cases.AgentConversationTests, PostgresFixture):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        PostgresFixture.setUp(self)

    def tearDown(self):
        PostgresFixture.tearDown(self)

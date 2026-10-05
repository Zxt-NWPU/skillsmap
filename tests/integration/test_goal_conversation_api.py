"""Reuse goal HTTP cases against a separately migrated PostgreSQL test schema."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "apps/api/tests"))
from test_goal_conversations import GoalConversationCases
from test_business_api import PostgresFixture


class PostgresGoalConversationTests(GoalConversationCases, PostgresFixture):
    pass

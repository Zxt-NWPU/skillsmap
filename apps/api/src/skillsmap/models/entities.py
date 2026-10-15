from sqlalchemy import String, Integer, Float, JSON, UniqueConstraint, ForeignKey
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(160), primary_key=True)
    username: Mapped[str] = mapped_column(String(40), unique=True)
    password_hash: Mapped[str] = mapped_column(String(512))


class SessionToken(Base):
    __tablename__ = "sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str | None] = mapped_column(
        String(160), ForeignKey("users.id"), nullable=True, index=True
    )
    csrf: Mapped[str] = mapped_column(String(128))
    expires_at: Mapped[float] = mapped_column(Float, index=True)


class AuthAttempt(Base):
    __tablename__ = "auth_attempts"
    id: Mapped[str] = mapped_column(String(160), primary_key=True)
    address_hash: Mapped[str] = mapped_column(String(64), index=True)
    at: Mapped[float] = mapped_column(Float)


class Goal(Base):
    __tablename__ = "goals"
    id: Mapped[str] = mapped_column(String(160), primary_key=True)
    owner_id: Mapped[str] = mapped_column(
        String(160), ForeignKey("users.id"), index=True
    )
    goal_version: Mapped[int] = mapped_column(Integer, default=1)
    graph_version: Mapped[int] = mapped_column(Integer, default=0)
    spec: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(32), default="draft")
    confirmed_at: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[str] = mapped_column(String(64))


class GoalRevision(Base):
    __tablename__ = "goal_revisions"
    id: Mapped[str] = mapped_column(String(200), primary_key=True)
    goal_id: Mapped[str] = mapped_column(
        String(160), ForeignKey("goals.id"), index=True
    )
    data: Mapped[dict] = mapped_column(JSON)


class LearningSprint(Base):
    __tablename__ = "learning_sprints"
    id: Mapped[str] = mapped_column(String(160), primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(160), ForeignKey("users.id"), index=True)
    goal_id: Mapped[str] = mapped_column(String(160), ForeignKey("goals.id"), unique=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    data: Mapped[dict] = mapped_column(JSON)
    updated_at: Mapped[str] = mapped_column(String(64))


class GraphVersion(Base):
    __tablename__ = "graph_versions"
    id: Mapped[str] = mapped_column(String(200), primary_key=True)
    goal_id: Mapped[str] = mapped_column(
        String(160), ForeignKey("goals.id"), index=True
    )
    version: Mapped[int] = mapped_column(Integer)
    data: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[str] = mapped_column(String(64))
    __table_args__ = (UniqueConstraint("goal_id", "version"),)


class Patch(Base):
    __tablename__ = "patches"
    id: Mapped[str] = mapped_column(String(160), primary_key=True)
    owner_id: Mapped[str] = mapped_column(
        String(160), ForeignKey("users.id"), index=True
    )
    goal_id: Mapped[str] = mapped_column(
        String(160), ForeignKey("goals.id"), index=True
    )
    status: Mapped[str] = mapped_column(String(32), default="proposed")
    data: Mapped[dict] = mapped_column(JSON)
    accepted_version: Mapped[int | None] = mapped_column(Integer, nullable=True)


class LearnerEvent(Base):
    __tablename__ = "learner_events"
    id: Mapped[str] = mapped_column(String(160), primary_key=True)
    owner_id: Mapped[str] = mapped_column(
        String(160), ForeignKey("users.id"), index=True
    )
    goal_id: Mapped[str] = mapped_column(
        String(160), ForeignKey("goals.id"), index=True
    )
    data: Mapped[dict] = mapped_column(JSON)
    recorded_at: Mapped[str] = mapped_column(String(64), index=True)


class View(Base):
    __tablename__ = "view_states"
    goal_id: Mapped[str] = mapped_column(
        String(160), ForeignKey("goals.id"), primary_key=True
    )
    version: Mapped[int] = mapped_column(Integer, default=0)
    data: Mapped[dict] = mapped_column(JSON)


class Job(Base):
    __tablename__ = "jobs"
    id: Mapped[str] = mapped_column(String(160), primary_key=True)
    owner_id: Mapped[str] = mapped_column(
        String(160), ForeignKey("users.id"), index=True
    )
    goal_id: Mapped[str] = mapped_column(
        String(160), ForeignKey("goals.id"), index=True
    )
    status: Mapped[str] = mapped_column(String(32), default="queued", index=True)
    payload: Mapped[dict] = mapped_column(JSON)
    result_patch_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    error: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    lease_until: Mapped[float] = mapped_column(Float, default=0)
    lease_token: Mapped[str | None] = mapped_column(String(160), nullable=True)
    created_at: Mapped[str] = mapped_column(String(64))


class Idempotency(Base):
    __tablename__ = "idempotency_records"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    owner_id: Mapped[str] = mapped_column(
        String(160), ForeignKey("users.id"), index=True
    )
    operation: Mapped[str] = mapped_column(String(512))
    key: Mapped[str] = mapped_column(String(160))
    request_hash: Mapped[str] = mapped_column(String(64))
    response: Mapped[dict] = mapped_column(JSON)
    __table_args__ = (UniqueConstraint("owner_id", "operation", "key"),)


class GoalConversation(Base):
    __tablename__ = "goal_conversations"
    id: Mapped[str] = mapped_column(String(160), primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(160), ForeignKey("users.id"), index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(32), default="draft")
    data: Mapped[dict] = mapped_column(JSON)
    updated_at: Mapped[str] = mapped_column(String(64))


class RulePractice(Base):
    __tablename__ = "rule_practices"
    id: Mapped[str] = mapped_column(String(160), primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(160), ForeignKey("users.id"), index=True)
    goal_id: Mapped[str | None] = mapped_column(String(160), ForeignKey("goals.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="offered")
    data: Mapped[dict] = mapped_column(JSON)
    updated_at: Mapped[str] = mapped_column(String(64))


class AgentConversation(Base):
    __tablename__ = "agent_conversations"
    id: Mapped[str] = mapped_column(String(160), primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(160), ForeignKey("users.id"), index=True)
    goal_id: Mapped[str | None] = mapped_column(String(160), ForeignKey("goals.id"), nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    data: Mapped[dict] = mapped_column(JSON)
    updated_at: Mapped[str] = mapped_column(String(64))


class AgentRun(Base):
    __tablename__ = "agent_runs"
    id: Mapped[str] = mapped_column(String(160), primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(160), ForeignKey("users.id"), index=True)
    conversation_id: Mapped[str] = mapped_column(String(160), ForeignKey("agent_conversations.id"), index=True)
    request_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(32), index=True)
    data: Mapped[dict] = mapped_column(JSON)
    updated_at: Mapped[str] = mapped_column(String(64))


class CandidateReviewRecord(Base):
    __tablename__ = "candidate_reviews"
    patch_id: Mapped[str] = mapped_column(String(160), ForeignKey("patches.id"), primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(160), ForeignKey("users.id"), index=True)
    data: Mapped[dict] = mapped_column(JSON)
    checked_at: Mapped[str] = mapped_column(String(64))


class UserMemory(Base):
    __tablename__ = "user_memories"
    id: Mapped[str] = mapped_column(String(160), primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(160), ForeignKey("users.id"), index=True)
    status: Mapped[str] = mapped_column(String(32), index=True, default="active")
    version: Mapped[int] = mapped_column(Integer, default=1)
    data: Mapped[dict] = mapped_column(JSON)
    updated_at: Mapped[str] = mapped_column(String(64), index=True)


class BoundedAgentConversation(Base):
    __tablename__ = "bounded_agent_conversations"
    id: Mapped[str] = mapped_column(String(160), primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(160), ForeignKey("users.id"), index=True)
    goal_id: Mapped[str | None] = mapped_column(String(160), ForeignKey("goals.id"), nullable=True, index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    data: Mapped[dict] = mapped_column(JSON)
    updated_at: Mapped[str] = mapped_column(String(64))


class FormalCheck(Base):
    __tablename__ = "formal_checks"
    id: Mapped[str] = mapped_column(String(160), primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(160), ForeignKey("users.id"), index=True)
    goal_id: Mapped[str] = mapped_column(String(160), ForeignKey("goals.id"), index=True)
    observer_id: Mapped[str | None] = mapped_column(String(160), ForeignKey("users.id"), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(32), default="offered")
    data: Mapped[dict] = mapped_column(JSON)
    updated_at: Mapped[str] = mapped_column(String(64))


class CapabilityTransfer(Base):
    __tablename__ = "capability_transfers"
    id: Mapped[str] = mapped_column(String(160), primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(160), ForeignKey("users.id"), index=True)
    source_goal_id: Mapped[str] = mapped_column(String(160), ForeignKey("goals.id"), index=True)
    target_goal_id: Mapped[str] = mapped_column(String(160), ForeignKey("goals.id"), index=True)
    status: Mapped[str] = mapped_column(String(32), default="active")
    data: Mapped[dict] = mapped_column(JSON)
    updated_at: Mapped[str] = mapped_column(String(64))


class WikiDocument(Base):
    __tablename__ = 'wiki_documents'
    id: Mapped[str] = mapped_column(String(160), primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(160), ForeignKey('users.id'), index=True)
    goal_id: Mapped[str] = mapped_column(String(160), ForeignKey('goals.id'), unique=True)
    version: Mapped[int] = mapped_column(Integer, default=0)
    data: Mapped[dict] = mapped_column(JSON)
    updated_at: Mapped[str] = mapped_column(String(64))


class WikiRevision(Base):
    __tablename__ = 'wiki_revisions'
    id: Mapped[str] = mapped_column(String(160), primary_key=True)
    document_id: Mapped[str] = mapped_column(String(160), ForeignKey('wiki_documents.id'), index=True)
    version: Mapped[int] = mapped_column(Integer)
    data: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[str] = mapped_column(String(64))

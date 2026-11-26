from __future__ import annotations
import json
from datetime import datetime, timezone
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, create_engine, event, inspect, select, text
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship, sessionmaker
from .domain import ReferencePlan, TravelRequirements

class Base(DeclarativeBase): pass

class SessionRecord(Base):
    """A durable planning conversation; distinct from a future itinerary."""
    __tablename__ = "sessions"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    revision: Mapped[int] = mapped_column(Integer, default=0)
    tool_context_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
    requirements_json: Mapped[str] = mapped_column(Text, default=lambda: TravelRequirements().model_dump_json())
    pending_json: Mapped[str] = mapped_column(Text, default="[]")
    requirements_version: Mapped[int] = mapped_column(Integer, default=0)
    reference_plan_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_strategy: Mapped[str] = mapped_column(String(32), default="general")
    answerable: Mapped[bool] = mapped_column(Boolean, default=True)
    required_clarifications_json: Mapped[str] = mapped_column(Text, default="[]")
    optional_fields_json: Mapped[str] = mapped_column(Text, default="[]")
    messages: Mapped[list["Message"]] = relationship(back_populates="session", cascade="all, delete-orphan")

class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (UniqueConstraint("session_id", "request_id", "role", name="uq_request_role"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("sessions.id", ondelete="CASCADE"), index=True)
    request_id: Mapped[str] = mapped_column(String(64), index=True)
    role: Mapped[str] = mapped_column(String(16))
    content: Mapped[str] = mapped_column(Text)
    response_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    session: Mapped[SessionRecord] = relationship(back_populates="messages")

class RequirementVersion(Base):
    __tablename__ = "requirement_versions"
    __table_args__ = (UniqueConstraint("session_id", "version", name="uq_requirement_version"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("sessions.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    requirements_json: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

class Database:
    def __init__(self, url: str):
        connect_args = {"check_same_thread": False, "timeout": 30} if url.startswith("sqlite") else {}
        self.engine = create_engine(url, connect_args=connect_args, pool_pre_ping=True)
        if url.startswith("sqlite"):
            @event.listens_for(self.engine, "connect")
            def sqlite_config(dbapi_connection, _):
                cursor=dbapi_connection.cursor(); cursor.execute("PRAGMA foreign_keys=ON"); cursor.execute("PRAGMA journal_mode=WAL"); cursor.close()
        self.SessionLocal = sessionmaker(self.engine, expire_on_commit=False)
    def create_all(self):
        Base.metadata.create_all(self.engine)
        if self.engine.url.get_backend_name()=="sqlite":
            existing={column["name"] for column in inspect(self.engine).get_columns("sessions")}
            additions={
                "revision":"INTEGER NOT NULL DEFAULT 0",
                "tool_context_json":"TEXT NOT NULL DEFAULT '{}'",
                "reference_plan_json":"TEXT",
                "last_strategy":"VARCHAR(32) NOT NULL DEFAULT 'general'",
                "answerable":"BOOLEAN NOT NULL DEFAULT 1",
                "required_clarifications_json":"TEXT NOT NULL DEFAULT '[]'",
                "optional_fields_json":"TEXT NOT NULL DEFAULT '[]'",
            }
            with self.engine.begin() as connection:
                for name,definition in additions.items():
                    if name not in existing:
                        connection.execute(text(f"ALTER TABLE sessions ADD COLUMN {name} {definition}"))
    def session(self) -> Session: return self.SessionLocal()

def load_requirements(row: SessionRecord) -> TravelRequirements:
    return TravelRequirements.model_validate_json(row.requirements_json)

def load_reference_plan(row: SessionRecord) -> ReferencePlan | None:
    return ReferencePlan.model_validate_json(row.reference_plan_json) if row.reference_plan_json else None

def ordered_messages(db: Session, session_id: str):
    return list(db.scalars(select(Message).where(Message.session_id==session_id).order_by(Message.id)))

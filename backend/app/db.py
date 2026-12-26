"""Database engine and ORM models (SQLite by default, Postgres in production)."""
from datetime import datetime, timezone

from sqlalchemy import (JSON, Boolean, DateTime, Float, ForeignKey, Index, Integer, String,
                        Text, UniqueConstraint, event, text)
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from .config import settings


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(80))
    password_hash: Mapped[str] = mapped_column(String(128))
    role: Mapped[str] = mapped_column(String(10), default="fan")  # fan | admin
    is_banned: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class SiteSetting(Base):
    __tablename__ = "site_settings"
    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    value: Mapped[str] = mapped_column(String(200))


class Match(Base):
    __tablename__ = "matches"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    title: Mapped[str] = mapped_column(String(120))
    team_a: Mapped[str] = mapped_column(String(60))
    team_b: Mapped[str] = mapped_column(String(60))
    overs: Mapped[int] = mapped_column(Integer, default=10)  # overs per innings
    status: Mapped[str] = mapped_column(String(12), default="upcoming")  # upcoming | live
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Ball(Base):
    """One delivery. `seq` is strictly increasing per match and is the replay cursor."""
    __tablename__ = "balls"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    match_id: Mapped[str] = mapped_column(ForeignKey("matches.id"), index=True)
    seq: Mapped[int] = mapped_column(Integer)
    game: Mapped[int] = mapped_column(Integer, default=1)  # the demo loops: game 1, 2, 3 ...
    innings: Mapped[int] = mapped_column(Integer)  # 1 | 2
    over: Mapped[int] = mapped_column(Integer)  # 0-based: over 12 is the 13th over, shown as "12.x"
    ball: Mapped[int] = mapped_column(Integer)  # legal balls bowled in this over after this delivery
    batting_team: Mapped[str] = mapped_column(String(60))
    batter: Mapped[str] = mapped_column(String(60))
    non_striker: Mapped[str] = mapped_column(String(60), default="")
    bowler: Mapped[str] = mapped_column(String(60))
    batter_runs: Mapped[int] = mapped_column(Integer, default=0)  # off the bat
    extras: Mapped[int] = mapped_column(Integer, default=0)
    extra_type: Mapped[str | None] = mapped_column(String(10), nullable=True)  # wide|noball|bye|legbye
    runs: Mapped[int] = mapped_column(Integer, default=0)  # total runs from this delivery
    is_legal: Mapped[bool] = mapped_column(Boolean, default=True)
    is_wicket: Mapped[bool] = mapped_column(Boolean, default=False)
    wicket_kind: Mapped[str | None] = mapped_column(String(20), nullable=True)
    dismissed: Mapped[str | None] = mapped_column(String(60), nullable=True)
    # running totals for the innings AFTER this delivery, so any client is correct to the ball
    total_runs: Mapped[int] = mapped_column(Integer, default=0)
    total_wickets: Mapped[int] = mapped_column(Integer, default=0)
    total_legal: Mapped[int] = mapped_column(Integer, default=0)
    innings_end: Mapped[bool] = mapped_column(Boolean, default=False)  # last delivery of the innings
    commentary: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    __table_args__ = (
        UniqueConstraint("match_id", "seq", name="uq_ball_seq"),
        Index("ix_ball_innings", "match_id", "game", "innings", "over"),
    )


class Prediction(Base):
    __tablename__ = "predictions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    match_id: Mapped[str] = mapped_column(ForeignKey("matches.id"), index=True)
    game: Mapped[int] = mapped_column(Integer)
    innings: Mapped[int] = mapped_column(Integer)
    over: Mapped[int] = mapped_column(Integer)
    bucket: Mapped[str] = mapped_column(String(5))
    points: Mapped[int | None] = mapped_column(Integer, nullable=True)  # null until scored
    over_runs: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    # one prediction per fan per over
    __table_args__ = (UniqueConstraint("user_id", "match_id", "game", "innings", "over", name="uq_pred"),)


class ChatMessage(Base):
    __tablename__ = "chat_messages"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    match_id: Mapped[str] = mapped_column(ForeignKey("matches.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    name: Mapped[str] = mapped_column(String(80))
    text: Mapped[str] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class InningsSummary(Base):
    __tablename__ = "innings_summaries"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    match_id: Mapped[str] = mapped_column(ForeignKey("matches.id"), index=True)
    game: Mapped[int] = mapped_column(Integer)
    innings: Mapped[int] = mapped_column(Integer)
    headline: Mapped[str] = mapped_column(String(300))
    highlights: Mapped[list] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (UniqueConstraint("match_id", "game", "innings", name="uq_summary"),)


engine = create_async_engine(
    settings.database_url,
    pool_pre_ping=True,
    **({} if settings.database_url.startswith("sqlite") else {"pool_size": 10, "max_overflow": 20}),
)

if settings.database_url.startswith("sqlite"):
    @event.listens_for(engine.sync_engine, "connect")
    def _sqlite_pragmas(dbapi_conn, _):  # WAL lets readers run while the simulator writes
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA synchronous=NORMAL")
        cur.execute("PRAGMA busy_timeout=5000")
        cur.close()

SessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


async def init_db() -> None:
    async with engine.begin() as conn:
        if not settings.database_url.startswith("sqlite"):
            await conn.execute(text("SELECT pg_advisory_xact_lock(74291038)"))
        await conn.run_sync(Base.metadata.create_all)
        if settings.database_url.startswith("sqlite"):
            cols = {row[1] for row in (await conn.execute(text("PRAGMA table_info(users)"))).fetchall()}
            if "is_banned" not in cols:
                await conn.execute(text("ALTER TABLE users ADD COLUMN is_banned BOOLEAN NOT NULL DEFAULT 0"))
        else:
            await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS is_banned BOOLEAN NOT NULL DEFAULT FALSE"))

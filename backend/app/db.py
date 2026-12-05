"""Database engine and session.

SQLite locally, Postgres on deploy, chosen by DATABASE_URL. Tables are created with
create_all (no migrations yet).
Decisions: docs/decisions/0001-backend-stack-and-db.md, 0019-hosting-and-pwa.md (Postgres)
"""

from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import DATABASE_URL

# SQLite rejects a connection used from another thread by default; FastAPI runs sync routes
# in a threadpool, so turn that check off (sessions are still one per request).
_connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}

# pool_pre_ping: Neon suspends idle compute and drops its connections (decision 0019); a
# quick check before reuse replaces a dead pooled connection instead of failing the request.
engine = create_engine(DATABASE_URL, connect_args=_connect_args, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False)


class Base(DeclarativeBase):
    pass


def init_db() -> None:
    """Create any missing tables. Does not alter existing ones (see decision 0001)."""
    import app.models  # noqa: F401  (registers the models on Base.metadata)

    Base.metadata.create_all(engine)


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one session per request, always closed."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

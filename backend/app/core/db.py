"""Database engine and tenant-scoped sessions.

Every request runs in a transaction that first sets `app.current_org_id` and
`app.current_user_id`. Row-level security policies (see migrations) read those
settings, so even a buggy query cannot return another tenant's rows.
"""
from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings


class Base(DeclarativeBase):
    pass


_engine = None
_SessionLocal = None


def engine():
    global _engine, _SessionLocal
    if _engine is None:
        _engine = create_engine(get_settings().database_url, pool_pre_ping=True, future=True)
        _SessionLocal = sessionmaker(bind=_engine, expire_on_commit=False)
    return _engine


def _apply(conn, info: dict) -> None:
    conn.execute(text("SELECT set_config('app.current_org_id', :o, true), set_config('app.current_user_id', :u, true), "
                      "set_config('app.platform_admin', :a, true)"),
                 {"o": info.get("org") or "", "u": info.get("user") or "", "a": "1" if info.get("admin") else ""})


def set_context(db: Session, org_id: UUID | str | None, user_id: UUID | str | None, *, admin: bool | None = None) -> None:
    """Bind tenant and user context to the session. Settings are transaction-local in Postgres, so they are
    re-applied automatically at the start of every later transaction on this session (see listener below)."""
    db.info["org"] = str(org_id) if org_id else ""
    db.info["user"] = str(user_id) if user_id else ""
    if admin is not None:
        db.info["admin"] = admin
    _apply(db.connection(), db.info)


@event.listens_for(Session, "after_begin")
def _reapply_context(session, transaction, connection):
    if "org" in session.info:
        _apply(connection, session.info)


def new_session() -> Session:
    engine()
    return _SessionLocal()


@contextmanager
def scoped_session(org_id=None, user_id=None) -> Iterator[Session]:
    """Session for background work, bound to one tenant."""
    db = new_session()
    try:
        set_context(db, org_id, user_id)
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

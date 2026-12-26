from collections.abc import Generator

from anyio import move_on_after
from fastapi import Depends, Request
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings
from app.core.errors import ApiError


class Base(DeclarativeBase):
    pass

settings = get_settings()
connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
# Reuse connections up to the same per-process limit as the request queue.
pool_options = ({"pool_size": settings.mysql_pool_size, "max_overflow": settings.mysql_max_overflow}
                if settings.database_url.startswith("mysql") else {})
engine = create_engine(settings.database_url, pool_pre_ping=True, connect_args=connect_args, **pool_options)
SessionLocal = sessionmaker(bind=engine, class_=Session, expire_on_commit=False)


async def database_slot(request: Request):
    # Wait outside the sync worker pool. Otherwise authentication can occupy every
    # worker waiting for connections held by requests that still need a worker.
    limiter = getattr(request.app.state, "mysql_slots", None)
    if limiter is None:
        yield
        return
    with move_on_after(30) as scope:
        await limiter.acquire()
    if scope.cancelled_caught:
        raise ApiError(503, "DATABASE_BUSY", "系统繁忙，请稍后重试")
    try:
        yield
    finally:
        limiter.release()


def get_db(_slot: None = Depends(database_slot)) -> Generator[Session, None, None]:
    with SessionLocal() as session:
        yield session


def read_committed_transaction(session: Session = Depends(get_db)) -> None:
    # Opt in before authentication or lookup opens the first snapshot. After waiting
    # for the order lock, read its latest dependent rows without locking missing keys.
    if session.get_bind().dialect.name == "mysql":
        session.connection(execution_options={"isolation_level": "READ COMMITTED"})

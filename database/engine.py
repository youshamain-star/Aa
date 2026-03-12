"""
Database engine and session management.
"""
import logging
from contextlib import asynccontextmanager
from typing import AsyncGenerator

from sqlalchemy import create_engine
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from sqlalchemy.orm import sessionmaker, Session

from config.settings import get_config
from database.models import Base

logger = logging.getLogger(__name__)

_async_engine = None
_sync_engine = None
_async_session_factory = None
_sync_session_factory = None


def get_engine(async_mode: bool = True):
    global _async_engine, _sync_engine
    cfg = get_config().db

    if async_mode:
        if _async_engine is None:
            _async_engine = create_async_engine(cfg.url, echo=False, pool_size=10, max_overflow=20)
        return _async_engine
    else:
        if _sync_engine is None:
            _sync_engine = create_engine(cfg.sync_url, echo=False, pool_size=10, max_overflow=20)
        return _sync_engine


def get_session_factory(async_mode: bool = True):
    global _async_session_factory, _sync_session_factory
    if async_mode:
        if _async_session_factory is None:
            _async_session_factory = async_sessionmaker(
                get_engine(async_mode=True), class_=AsyncSession, expire_on_commit=False
            )
        return _async_session_factory
    else:
        if _sync_session_factory is None:
            _sync_session_factory = sessionmaker(bind=get_engine(async_mode=False))
        return _sync_session_factory


@asynccontextmanager
async def get_session() -> AsyncGenerator[AsyncSession, None]:
    factory = get_session_factory(async_mode=True)
    async with factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


def get_sync_session() -> Session:
    factory = get_session_factory(async_mode=False)
    return factory()


async def init_db():
    engine = get_engine(async_mode=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    logger.info("Database tables created successfully.")


def init_db_sync():
    engine = get_engine(async_mode=False)
    Base.metadata.create_all(engine)
    logger.info("Database tables created successfully (sync).")

"""Automated tests for the ClarityAI database access layer."""

import asyncio
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.db.base import Base
from app.db.session import AsyncSessionLocal, engine, get_db


def test_declarative_base():
    """Verify that the shared ORM metadata is available."""
    assert Base.metadata is not None


def test_async_engine():
    """Verify asynchronous engine configuration."""
    assert isinstance(engine, AsyncEngine)
    assert engine.dialect.is_async is True
    assert engine.url.drivername == "postgresql+psycopg"
    assert engine.url.username == "ragapp"
    assert engine.url.database == "ragdb"


def test_session_factory():
    """Verify session factory configuration."""
    assert AsyncSessionLocal.class_ is AsyncSession
    assert AsyncSessionLocal.kw["bind"] is engine
    assert AsyncSessionLocal.kw["expire_on_commit"] is False
    assert AsyncSessionLocal.kw["autoflush"] is False


def test_independent_sessions():
    """Verify that sessions are independent."""

    async def run():
        async with AsyncSessionLocal() as session1:
            async with AsyncSessionLocal() as session2:
                assert isinstance(session1, AsyncSession)
                assert isinstance(session2, AsyncSession)
                assert session1 is not session2
                assert session1.bind is engine
                assert session2.bind is engine

    asyncio.run(run())


def test_database_dependency_rollback():
    """Verify rollback and cleanup when an exception occurs."""

    async def run():
        mock_session = AsyncMock(spec=AsyncSession)
        mock_session.__aenter__.return_value = mock_session
        mock_session.__aexit__.return_value = False

        dependency = asynccontextmanager(get_db)

        with patch(
            "app.db.session.AsyncSessionLocal",
            return_value=mock_session,
        ):
            with pytest.raises(RuntimeError):
                async with dependency():
                    raise RuntimeError("Simulated failure")

        mock_session.rollback.assert_awaited_once()
        mock_session.__aexit__.assert_awaited_once()

    asyncio.run(run())


def test_live_database_connection():
    """Verify real PostgreSQL connectivity."""

    async def run():
        dependency = asynccontextmanager(get_db)

        try:
            async with dependency() as session:
                result = await session.execute(text("SELECT 1"))
                assert result.scalar_one() == 1

                result = await session.execute(
                    text("SELECT current_database(), current_user")
                )

                assert tuple(result.one()) == ("ragdb", "ragapp")

            assert engine.pool.checkedout() == 0

        finally:
            await engine.dispose()

    asyncio.run(run())


def test_restricted_database_role():
    """Verify application role security restrictions."""

    async def run():
        try:
            async with AsyncSessionLocal() as session:
                result = await session.execute(
                    text("""
                        SELECT
                            rolsuper,
                            rolcreatedb,
                            rolcreaterole,
                            rolbypassrls,
                            rolcanlogin
                        FROM pg_roles
                        WHERE rolname = current_user
                    """)
                )

                assert tuple(result.one()) == (
                    False,
                    False,
                    False,
                    False,
                    True,
                )

        finally:
            await engine.dispose()

    asyncio.run(run())


def test_pgvector_operations():
    """Verify pgvector extension and distance calculations."""

    async def run():
        try:
            async with AsyncSessionLocal() as session:
                result = await session.execute(
                    text("""
                        SELECT extversion
                        FROM pg_extension
                        WHERE extname = 'vector'
                    """)
                )

                assert result.scalar_one()

                result = await session.execute(
                    text("""
                        SELECT '[1,2,3]'::vector
                        <-> '[1,2,3]'::vector
                    """)
                )

                assert result.scalar_one() == 0.0

        finally:
            await engine.dispose()

    asyncio.run(run())

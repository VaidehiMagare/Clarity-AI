"""Shared database integration testing fixtures for ClarityAI."""

from unittest.mock import AsyncMock

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import engine, get_db
from app.main import app


@pytest.fixture
def anyio_backend():
    """Run asynchronous tests using asyncio."""

    return "asyncio"


@pytest.fixture
def background_processor(monkeypatch):
    """Prevent actual background inference during API tests."""

    processor = AsyncMock(
        return_value=True
    )

    # Replace the processor used by the upload endpoint.
    monkeypatch.setattr(
        "app.api.documents.process_document",
        processor,
    )

    return processor


@pytest.fixture
async def registration_client(
    anyio_backend,
    background_processor,
):
    """Provide an API client with an isolated database transaction."""


@pytest.fixture
def background_processor(monkeypatch):
    """Prevent real background inference during API tests."""

    processor = AsyncMock(
        return_value=True
    )

    # Replace the processor reference used by the upload endpoint.
    monkeypatch.setattr(
        "app.api.documents.process_document",
        processor,
    )

    return processor


@pytest.fixture
async def registration_client(
    anyio_backend,
    background_processor,
):
    """Provide an API client with an isolated database transaction."""

    try:
        async with engine.connect() as connection:
            transaction = await connection.begin()

            async def override_get_db():
                async with AsyncSession(
                    bind=connection,
                    expire_on_commit=False,
                    join_transaction_mode="create_savepoint",
                ) as session:
                    try:
                        yield session
                    except Exception:
                        await session.rollback()
                        raise

            app.dependency_overrides[get_db] = override_get_db

            try:
                transport = httpx.ASGITransport(app=app)

                async with httpx.AsyncClient(
                    transport=transport,
                    base_url="http://test",
                ) as client:
                    yield client, connection

            finally:
                app.dependency_overrides.pop(get_db, None)

                # Remove all database changes made during this test.
                await transaction.rollback()

    finally:
        await engine.dispose()
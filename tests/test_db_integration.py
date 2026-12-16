"""Verify FastAPI database dependency injection over HTTP."""

from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import engine, get_db


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage database engine resources during testing."""
    try:
        yield
    finally:
        await engine.dispose()


def test_fastapi_database_dependency():
    """Verify database session injection through an HTTP request."""

    test_app = FastAPI(lifespan=lifespan)

    @test_app.get("/test-db")
    async def test_db(
        db: Annotated[AsyncSession, Depends(get_db)],
    ):
        result = await db.execute(
            text("SELECT 1, current_user")
        )

        value, username = result.one()

        return {
            "database_connected": value == 1,
            "database_user": username,
        }

    with TestClient(test_app) as client:
        response = client.get("/test-db")

        assert response.status_code == 200

        assert response.json() == {
            "database_connected": True,
            "database_user": "ragapp",
        }

        assert engine.pool.checkedout() == 0

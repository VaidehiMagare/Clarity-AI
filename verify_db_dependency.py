import asyncio
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, patch

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db, engine


async def main():
    dependency = asynccontextmanager(get_db)

    # Verify normal dependency execution
    async with dependency() as session:
        print("Valid async session:", isinstance(session, AsyncSession))
        print("Correct engine binding:", session.bind is engine)

    print("Normal dependency execution: PASSED")

    # Verify independent sessions
    async with dependency() as session1, dependency() as session2:
        print("Independent sessions:", session1 is not session2)

    # Verify exception handling
    async with dependency() as session:
        print("Dependency can be reused:", isinstance(session, AsyncSession))

    try:
        async with dependency() as session:
            with patch.object(
                session, "rollback", new_callable=AsyncMock
            ) as rollback_mock:
                try:
                    raise RuntimeError("Simulated database failure")
                except RuntimeError:
                    raise
    except RuntimeError as exc:
        print("Exception propagated:", str(exc))

    # Verify rollback and close using a controlled session
    mock_session = AsyncMock(spec=AsyncSession)
    mock_session.__aenter__.return_value = mock_session
    mock_session.__aexit__.return_value = False

    with patch(
        "app.db.session.AsyncSessionLocal",
        return_value=mock_session,
    ):
        try:
            async with dependency():
                raise RuntimeError("Rollback test")
        except RuntimeError:
            pass

        print("Rollback called:", mock_session.rollback.await_count == 1)
        print("Session cleanup called:", mock_session.__aexit__.await_count == 1)

    print("Checked-out connections:", engine.pool.checkedout())

    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())

import asyncio

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import AsyncSessionLocal, engine


async def main():
    async with AsyncSessionLocal() as session1, AsyncSessionLocal() as session2:
        print("Session 1 type:", type(session1).__name__)
        print("Session 2 type:", type(session2).__name__)
        print("Valid async session:", isinstance(session1, AsyncSession))
        print("Independent sessions:", session1 is not session2)
        print("Shared engine:", session1.bind is session2.bind is engine)

    print("Checked-out connections:", engine.pool.checkedout())
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())

# # """Asynchronous database engine and session management."""

# # from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

# # from app.core.config import AppSettings


# # settings = AppSettings()

# # engine: AsyncEngine = create_async_engine(
# #     settings.database_url,
# #     echo=False,
# #     pool_pre_ping=True,
# #     pool_size=5,
# #     max_overflow=10,
# #     pool_timeout=30,
# # )


# """Asynchronous database engine and session management."""

# from sqlalchemy.ext.asyncio import (
#     AsyncEngine,
#     AsyncSession,
#     async_sessionmaker,
#     create_async_engine,
# )

# from app.core.config import AppSettings


# settings = AppSettings()


# # Asynchronous database engine
# engine: AsyncEngine = create_async_engine(
#     settings.database_url,
#     echo=False,
#     pool_pre_ping=True,
#     pool_size=5,
#     max_overflow=10,
#     pool_timeout=30,
# )


# # Asynchronous session factory
# AsyncSessionLocal = async_sessionmaker(
#     bind=engine,
#     class_=AsyncSession,
#     expire_on_commit=False,
#     autoflush=False,
# )

"""Asynchronous database engine and session management."""

from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import AppSettings


settings = AppSettings()


# Asynchronous database engine
engine: AsyncEngine = create_async_engine(
    settings.database_url,
    echo=False,
    pool_pre_ping=True,
    pool_size=5,
    max_overflow=10,
    pool_timeout=30,
)


# Asynchronous session factory
AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


# Request-scoped database dependency
async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Provide an asynchronous database session."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise

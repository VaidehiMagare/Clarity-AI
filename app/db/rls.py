"""PostgreSQL Row-Level Security helpers for ClarityAI."""

from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def set_current_user_id(
    db: AsyncSession,
    user_id: UUID,
) -> None:
    """Set the authenticated identity for the current transaction."""

    await db.execute(
        text(
            """
            SELECT set_config(
                'app.current_user_id',
                :user_id,
                true
            )
            """
        ),
        {"user_id": str(user_id)},
    )
"""Authentication endpoints for ClarityAI."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.db.session import get_db
from app.models import User
from app.schemas import UserRegister, UserResponse


router = APIRouter(
    prefix="/auth",
    tags=["Authentication"],
)


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
)
async def register_user(
    user_data: UserRegister,
    db: AsyncSession = Depends(get_db),
) -> UserResponse:
    """Register a new ClarityAI user."""

    # Hash the password before storing it.
    hashed_password = await hash_password(
        user_data.password.get_secret_value()
    )

    # Let PostgreSQL enforce email uniqueness atomically.
    statement = (
        insert(User)
        .values(
            full_name=user_data.full_name,
            email=user_data.email,
            password_hash=hashed_password,
        )
        .on_conflict_do_nothing(
            index_elements=[User.email]
        )
        .returning(User)
    )

    result = await db.execute(statement)

    new_user = result.scalar_one_or_none()

    # A duplicate email produces no inserted row.
    if new_user is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    # Validate the response before committing the transaction.
    response = UserResponse.model_validate(new_user)

    await db.commit()

    return response
"""SQLAlchemy model representing registered ClarityAI users."""

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, String, Uuid, func, true
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class User(Base):
    """Database representation of a ClarityAI user."""

    __tablename__ = "users"

    # Generate a unique identifier for each new user.
    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    # User's display name.
    full_name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    # Each normalized email address must be unique.
    email: Mapped[str] = mapped_column(
        String(320),
        unique=True,
        nullable=False,
    )

    # Store only the hashed password.
    password_hash: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    # New accounts are active by default.
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=true(),
    )

    # PostgreSQL generates the account creation timestamp.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    # Update the timestamp during SQLAlchemy-managed updates.
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
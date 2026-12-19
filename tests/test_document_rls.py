"""Integration tests for PostgreSQL document ownership isolation."""

import secrets
import uuid

import pytest
from sqlalchemy import delete, insert, select, text, update
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.db.rls import set_current_user_id
from app.db.session import engine
from app.models import Document, User


@pytest.fixture
async def rls_session(anyio_backend):
    """Provide an isolated PostgreSQL transaction for RLS tests."""

    try:
        async with engine.connect() as connection:
            transaction = await connection.begin()

            try:
                async with AsyncSession(
                    bind=connection,
                    expire_on_commit=False,
                    join_transaction_mode="create_savepoint",
                ) as session:
                    yield session

            finally:
                await transaction.rollback()

    finally:
        await engine.dispose()


async def create_user(db: AsyncSession) -> uuid.UUID:
    """Create a temporary user for isolation testing."""

    user_id = uuid.uuid4()

    password_hash = await hash_password(
        secrets.token_urlsafe(24)
    )

    await db.execute(
        insert(User).values(
            id=user_id,
            full_name="RLS Test User",
            email=f"rls-{user_id.hex}@example.com",
            password_hash=password_hash,
        )
    )

    return user_id


async def create_document(
    db: AsyncSession,
    user_id: uuid.UUID,
) -> uuid.UUID:
    """Insert temporary document metadata."""

    document_id = uuid.uuid4()

    await db.execute(
        insert(Document).values(
            id=document_id,
            user_id=user_id,
            original_filename="Requirements.pdf",
            storage_filename=f"{document_id}.pdf",
            file_size=1024,
        )
    )

    return document_id


@pytest.mark.anyio
async def test_restricted_application_role(rls_session):
    """Ensure RLS tests run through the restricted database role."""

    result = await rls_session.execute(
        text(
            """
            SELECT current_user, rolsuper, rolbypassrls
            FROM pg_roles
            WHERE rolname = current_user
            """
        )
    )

    role, superuser, bypass_rls = result.one()

    assert role == "ragapp"
    assert superuser is False
    assert bypass_rls is False


@pytest.mark.anyio
async def test_two_users_see_only_own_documents(rls_session):
    """Verify isolation without an explicit user_id query filter."""

    db = rls_session

    user_a = await create_user(db)
    user_b = await create_user(db)

    await set_current_user_id(db, user_a)
    document_a = await create_document(db, user_a)

    await set_current_user_id(db, user_b)
    document_b = await create_document(db, user_b)

    # User B must only see their own document.
    result_b = await db.scalars(
        select(Document.id)
    )

    assert set(result_b.all()) == {document_b}

    # Switch the transaction identity to user A.
    await set_current_user_id(db, user_a)

    result_a = await db.scalars(
        select(Document.id)
    )

    assert set(result_a.all()) == {document_a}


@pytest.mark.anyio
async def test_cross_user_insert_rejected(rls_session):
    """Prevent one user from inserting another user's document."""

    db = rls_session

    user_a = await create_user(db)
    user_b = await create_user(db)

    await set_current_user_id(db, user_a)

    with pytest.raises(ProgrammingError) as error:
        async with db.begin_nested():
            await create_document(db, user_b)

    # PostgreSQL insufficient privilege / RLS violation.
    assert error.value.orig.sqlstate == "42501"


@pytest.mark.anyio
async def test_cross_user_update_blocked(rls_session):
    """Prevent modification of another user's document."""

    db = rls_session

    user_a = await create_user(db)
    user_b = await create_user(db)

    await set_current_user_id(db, user_a)
    document_a = await create_document(db, user_a)

    await set_current_user_id(db, user_b)

    result = await db.execute(
        update(Document)
        .where(Document.id == document_a)
        .values(status="FAILED")
        .execution_options(synchronize_session=False)
    )

    assert result.rowcount == 0

    # Verify that the owner's document remains unchanged.
    await set_current_user_id(db, user_a)

    status = await db.scalar(
        select(Document.status).where(
            Document.id == document_a
        )
    )

    assert status == "PENDING"


@pytest.mark.anyio
async def test_cross_user_delete_blocked(rls_session):
    """Prevent deletion of another user's document."""

    db = rls_session

    user_a = await create_user(db)
    user_b = await create_user(db)

    await set_current_user_id(db, user_a)
    document_a = await create_document(db, user_a)

    await set_current_user_id(db, user_b)

    result = await db.execute(
        delete(Document)
        .where(Document.id == document_a)
        .execution_options(synchronize_session=False)
    )

    assert result.rowcount == 0

    # Confirm that the document still exists for its owner.
    await set_current_user_id(db, user_a)

    existing_id = await db.scalar(
        select(Document.id).where(
            Document.id == document_a
        )
    )

    assert existing_id == document_a


@pytest.mark.anyio
async def test_missing_identity_hides_documents(rls_session):
    """Ensure an empty user context cannot expose documents."""

    db = rls_session

    user_id = await create_user(db)

    await set_current_user_id(db, user_id)
    await create_document(db, user_id)

    # Clear the transaction identity.
    await db.execute(
        text(
            """
            SELECT set_config(
                'app.current_user_id',
                '',
                true
            )
            """
        )
    )

    result = await db.scalars(
        select(Document.id)
    )

    assert result.all() == []
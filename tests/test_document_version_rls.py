"""Integration tests for document version security and integrity."""

import secrets
from datetime import date
from uuid import UUID, uuid4

import pytest

from sqlalchemy import delete, insert, select, text, update
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.rls import set_current_user_id
from app.models import (
    Document,
    DocumentUpdateType,
    DocumentVersion,
)


pytestmark = pytest.mark.anyio


async def register_user(client):
    """Register an isolated test user."""

    response = await client.post(
        "/auth/register",
        json={
            "full_name": "Version Test User",
            "email": f"version-{uuid4().hex}@example.com",
            "password": secrets.token_urlsafe(24),
        },
    )

    assert response.status_code == 201

    return UUID(response.json()["id"])


async def create_document(db, user_id):
    """Create temporary document metadata."""

    await set_current_user_id(db, user_id)

    document_id = uuid4()

    await db.execute(
        insert(Document).values(
            id=document_id,
            user_id=user_id,
            original_filename="company-policy.pdf",
            storage_filename=f"{document_id}.pdf",
            file_size=1024,
        )
    )

    return document_id


async def create_version(
    db,
    user_id,
    document_id,
    family_id,
    number=1,
    previous=None,
    update_type=DocumentUpdateType.ORIGINAL,
    effective_from=date(2024, 1, 1),
    effective_to=None,
):
    """Insert version metadata under the current identity."""

    await db.execute(
        insert(DocumentVersion).values(
            document_id=document_id,
            user_id=user_id,
            family_id=family_id,
            version_number=number,
            previous_version_number=previous,
            update_type=update_type,
            effective_from=effective_from,
            effective_to=effective_to,
        )
    )


@pytest.fixture
async def version_context(registration_client):
    """Create isolated users, documents and version metadata."""

    client, connection = registration_client

    user_a = await register_user(client)
    user_b = await register_user(client)

    async with AsyncSession(
        bind=connection,
        expire_on_commit=False,
        join_transaction_mode="create_savepoint",
    ) as db:

        document_a = await create_document(db, user_a)
        document_b = await create_document(db, user_b)

        family_a = uuid4()
        family_b = uuid4()

        await set_current_user_id(db, user_a)

        await create_version(
            db,
            user_a,
            document_a,
            family_a,
        )

        await set_current_user_id(db, user_b)

        await create_version(
            db,
            user_b,
            document_b,
            family_b,
        )

        yield {
            "db": db,
            "user_a": user_a,
            "user_b": user_b,
            "document_a": document_a,
            "document_b": document_b,
            "family_a": family_a,
            "family_b": family_b,
        }


async def test_restricted_database_role(version_context):
    db = version_context["db"]

    role = await db.scalar(
        text("SELECT current_user")
    )

    assert role == "ragapp"


async def test_user_version_isolation(version_context):
    ctx = version_context
    db = ctx["db"]

    await set_current_user_id(db, ctx["user_a"])

    result = await db.scalars(
        select(DocumentVersion.document_id)
    )

    assert result.all() == [ctx["document_a"]]


async def test_second_user_version_isolation(version_context):
    ctx = version_context
    db = ctx["db"]

    await set_current_user_id(db, ctx["user_b"])

    result = await db.scalars(
        select(DocumentVersion.document_id)
    )

    assert result.all() == [ctx["document_b"]]


async def test_replacement_version(version_context):
    ctx = version_context
    db = ctx["db"]

    new_document = await create_document(
        db,
        ctx["user_a"],
    )

    await create_version(
        db,
        ctx["user_a"],
        new_document,
        ctx["family_a"],
        number=2,
        previous=1,
        update_type=DocumentUpdateType.REPLACEMENT,
        effective_from=date(2025, 1, 1),
    )

    versions = await db.scalars(
        select(DocumentVersion.version_number)
        .order_by(DocumentVersion.version_number)
    )

    assert versions.all() == [1, 2]


async def test_amendment_version(version_context):
    ctx = version_context
    db = ctx["db"]

    new_document = await create_document(
        db,
        ctx["user_a"],
    )

    await create_version(
        db,
        ctx["user_a"],
        new_document,
        ctx["family_a"],
        number=2,
        previous=1,
        update_type=DocumentUpdateType.AMENDMENT,
        effective_from=date(2025, 1, 1),
    )

    result = await db.scalar(
        select(DocumentVersion.update_type)
        .where(DocumentVersion.document_id == new_document)
    )

    assert result == DocumentUpdateType.AMENDMENT


async def test_duplicate_version_rejected(version_context):
    ctx = version_context
    db = ctx["db"]

    new_document = await create_document(
        db,
        ctx["user_a"],
    )

    with pytest.raises(IntegrityError) as exc:
        async with db.begin_nested():
            await create_version(
                db,
                ctx["user_a"],
                new_document,
                ctx["family_a"],
            )

    assert exc.value.orig.sqlstate == "23505"


async def test_missing_previous_version_rejected(
    version_context,
):
    ctx = version_context
    db = ctx["db"]

    new_document = await create_document(
        db,
        ctx["user_a"],
    )

    with pytest.raises(IntegrityError) as exc:
        async with db.begin_nested():
            await create_version(
                db,
                ctx["user_a"],
                new_document,
                ctx["family_a"],
                number=3,
                previous=2,
                update_type=DocumentUpdateType.REPLACEMENT,
            )

    assert exc.value.orig.sqlstate == "23503"


async def test_invalid_version_sequence(version_context):
    ctx = version_context
    db = ctx["db"]

    new_document = await create_document(
        db,
        ctx["user_a"],
    )

    with pytest.raises(IntegrityError) as exc:
        async with db.begin_nested():
            await create_version(
                db,
                ctx["user_a"],
                new_document,
                ctx["family_a"],
                number=3,
                previous=1,
                update_type=DocumentUpdateType.REPLACEMENT,
            )

    assert exc.value.orig.sqlstate == "23514"


async def test_invalid_effective_dates(version_context):
    ctx = version_context
    db = ctx["db"]

    new_document = await create_document(
        db,
        ctx["user_a"],
    )

    with pytest.raises(IntegrityError) as exc:
        async with db.begin_nested():
            await create_version(
                db,
                ctx["user_a"],
                new_document,
                uuid4(),
                effective_from=date(2026, 1, 1),
                effective_to=date(2025, 1, 1),
            )

    assert exc.value.orig.sqlstate == "23514"


async def test_cross_user_insert_rejected(version_context):
    ctx = version_context
    db = ctx["db"]

    new_document = await create_document(
        db,
        ctx["user_b"],
    )

    await set_current_user_id(db, ctx["user_a"])

    with pytest.raises(DBAPIError) as exc:
        async with db.begin_nested():
            await create_version(
                db,
                ctx["user_b"],
                new_document,
                uuid4(),
            )

    assert exc.value.orig.sqlstate == "42501"


async def test_document_owner_mismatch_rejected(
    version_context,
):
    ctx = version_context
    db = ctx["db"]

    new_document = await create_document(
        db,
        ctx["user_b"],
    )

    await set_current_user_id(db, ctx["user_a"])

    with pytest.raises(IntegrityError) as exc:
        async with db.begin_nested():
            await create_version(
                db,
                ctx["user_a"],
                new_document,
                uuid4(),
            )

    assert exc.value.orig.sqlstate == "23503"


async def test_cross_user_update_blocked(version_context):
    ctx = version_context
    db = ctx["db"]

    await set_current_user_id(db, ctx["user_a"])

    result = await db.execute(
        update(DocumentVersion)
        .where(
            DocumentVersion.document_id == ctx["document_b"]
        )
        .values(effective_to=date(2026, 12, 31))
    )

    assert result.rowcount == 0


async def test_effective_end_date_update_allowed(
    version_context,
):
    ctx = version_context
    db = ctx["db"]

    await set_current_user_id(db, ctx["user_a"])

    result = await db.execute(
        update(DocumentVersion)
        .where(
            DocumentVersion.document_id == ctx["document_a"]
        )
        .values(effective_to=date(2025, 12, 31))
    )

    assert result.rowcount == 1


async def test_version_number_update_denied(
    version_context,
):
    ctx = version_context
    db = ctx["db"]

    await set_current_user_id(db, ctx["user_a"])

    with pytest.raises(DBAPIError) as exc:
        async with db.begin_nested():
            await db.execute(
                update(DocumentVersion)
                .where(
                    DocumentVersion.document_id
                    == ctx["document_a"]
                )
                .values(version_number=5)
            )

    assert exc.value.orig.sqlstate == "42501"


async def test_direct_version_deletion_denied(
    version_context,
):
    ctx = version_context
    db = ctx["db"]

    await set_current_user_id(db, ctx["user_a"])

    with pytest.raises(DBAPIError) as exc:
        async with db.begin_nested():
            await db.execute(
                delete(DocumentVersion)
                .where(
                    DocumentVersion.document_id
                    == ctx["document_a"]
                )
            )

    assert exc.value.orig.sqlstate == "42501"


async def test_document_deletion_cascades(version_context):
    ctx = version_context
    db = ctx["db"]

    await set_current_user_id(db, ctx["user_a"])

    await db.execute(
        delete(Document)
        .where(Document.id == ctx["document_a"])
    )

    result = await db.scalar(
        select(DocumentVersion.document_id)
        .where(
            DocumentVersion.document_id == ctx["document_a"]
        )
    )

    assert result is None


async def test_previous_version_deletion_blocked(
    version_context,
):
    ctx = version_context
    db = ctx["db"]

    new_document = await create_document(
        db,
        ctx["user_a"],
    )

    await create_version(
        db,
        ctx["user_a"],
        new_document,
        ctx["family_a"],
        number=2,
        previous=1,
        update_type=DocumentUpdateType.REPLACEMENT,
        effective_from=date(2025, 1, 1),
    )

    with pytest.raises(IntegrityError) as exc:
        async with db.begin_nested():
            await db.execute(
                delete(Document)
                .where(Document.id == ctx["document_a"])
            )

    assert exc.value.orig.sqlstate == "23503"


async def test_missing_identity_hides_versions(
    version_context,
):
    db = version_context["db"]

    await db.execute(
        text(
            "SELECT set_config('app.current_user_id', '', true)"
        )
    )

    result = await db.scalars(
        select(DocumentVersion.document_id)
    )

    assert result.all() == []
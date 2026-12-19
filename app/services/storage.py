"""Local filesystem storage for uploaded PDF documents."""

import asyncio
from pathlib import Path
from uuid import UUID

from app.core.config import DocumentSettings


settings = DocumentSettings()


def get_document_path(
    document_id: UUID,
    directory: Path | None = None,
) -> Path:
    """Build a storage path using a validated document UUID."""

    if not isinstance(document_id, UUID):
        raise ValueError(
            "A valid document UUID is required."
        )

    root = directory or settings.upload_directory

    return root / f"{document_id}.pdf"


def save_document(
    document_id: UUID,
    content: bytes,
    directory: Path | None = None,
) -> str:
    """Save validated PDF content without overwriting existing files."""

    path = get_document_path(
        document_id,
        directory,
    )

    # Create the storage directory when first needed.
    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    # Exclusive creation prevents accidental overwrites.
    with path.open("xb") as file:
        try:
            file.write(content)
        except OSError:
            file.close()
            path.unlink(missing_ok=True)
            raise

    return path.name


async def save_document_async(
    document_id: UUID,
    content: bytes,
    directory: Path | None = None,
) -> str:
    """Save PDF content without blocking the event loop."""

    return await asyncio.to_thread(
        save_document,
        document_id,
        content,
        directory,
    )


async def delete_document_file(
    document_id: UUID,
    directory: Path | None = None,
) -> None:
    """Remove a stored PDF after ownership has been verified."""

    path = get_document_path(
        document_id,
        directory,
    )

    await asyncio.to_thread(
        path.unlink,
        missing_ok=True,
    )
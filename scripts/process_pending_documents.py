# """Process pending PDFs belonging to an authenticated ClarityAI user."""

# import argparse
# import asyncio
# import warnings

# from getpass import GetPassWarning, getpass
# from uuid import UUID

# from jwt.exceptions import InvalidTokenError
# from sqlalchemy import select

# from app.core.config import JWTSettings
# from app.core.jwt import decode_access_token

# from app.db.rls import set_current_user_id
# from app.db.session import AsyncSessionLocal, engine

# from app.models import (
#     Document,
#     DocumentStatus,
#     User,
# )

# from app.services.document_processor import process_document
# from app.services.storage import get_document_path


# def authenticate() -> UUID:
#     """Read and verify a JWT without displaying it."""

#     # Stop if the terminal cannot hide the token.
#     with warnings.catch_warnings():
#         warnings.simplefilter(
#             "error",
#             GetPassWarning,
#         )

#         token = getpass(
#             "Enter your ClarityAI access token: "
#         ).strip()

#     if not token:
#         raise InvalidTokenError(
#             "An access token is required."
#         )

#     return decode_access_token(
#         token,
#         JWTSettings(),
#     )


# async def get_pending_documents(
#     user_id: UUID,
# ) -> list[UUID]:
#     """Retrieve pending document IDs for the authenticated user."""

#     async with AsyncSessionLocal.begin() as db:

#         user = await db.get(
#             User,
#             user_id,
#         )

#         if user is None or not user.is_active:
#             raise PermissionError(
#                 "The account is unavailable or inactive."
#             )

#         # Enforce PostgreSQL row-level security.
#         await set_current_user_id(
#             db,
#             user_id,
#         )

#         statement = (
#             select(Document.id)
#             .where(
#                 Document.user_id == user_id,
#                 Document.status == DocumentStatus.PENDING,
#             )
#             .order_by(
#                 Document.created_at.asc(),
#                 Document.id.asc(),
#             )
#         )

#         result = await db.scalars(statement)

#         return list(result.all())


# async def run_backfill(
#     user_id: UUID,
#     dry_run: bool,
# ) -> int:
#     """Process pending documents without touching completed records."""

#     document_ids = await get_pending_documents(
#         user_id
#     )

#     print()
#     print("Pending documents found:", len(document_ids))

#     if not document_ids:
#         print("No pending documents require processing.")
#         return 0

#     available_documents = []

#     for document_id in document_ids:

#         file_path = get_document_path(
#             document_id
#         )

#         exists = await asyncio.to_thread(
#             file_path.is_file
#         )

#         print()
#         print("Document ID:", document_id)
#         print("Stored PDF available:", exists)

#         if exists:
#             available_documents.append(document_id)

#     missing_count = (
#         len(document_ids) - len(available_documents)
#     )

#     if dry_run:
#         print()
#         print("Dry run complete.")
#         print("Eligible documents:", len(available_documents))
#         print("Missing files:", missing_count)
#         print("No database changes were made.")

#         return 0

#     processed_count = 0
#     unsuccessful_count = 0

#     # Process documents sequentially to limit resource usage.
#     for index, document_id in enumerate(
#         available_documents,
#         start=1,
#     ):
#         print()
#         print(
#             f"Processing document "
#             f"{index}/{len(available_documents)}"
#         )

#         print("Document ID:", document_id)

#         try:
#             success = await process_document(
#                 document_id=document_id,
#                 user_id=user_id,
#             )

#         except Exception as exc:
#             # Avoid exposing database parameters or document text.
#             print(
#                 "Processing error:",
#                 type(exc).__name__,
#             )

#             unsuccessful_count += 1

#             continue

#         if success:
#             processed_count += 1
#             print("Result: PROCESSED")

#         else:
#             unsuccessful_count += 1
#             print("Result: FAILED or SKIPPED")

#     print()
#     print("Backfill summary")
#     print("------------------------------")
#     print("Pending documents:", len(document_ids))
#     print("Successfully processed:", processed_count)
#     print("Failed or skipped:", unsuccessful_count)
#     print("Missing files:", missing_count)

#     if unsuccessful_count or missing_count:
#         return 1

#     return 0


# async def main(
#     dry_run: bool,
# ) -> int:
#     """Authenticate and execute the maintenance operation."""

#     try:
#         user_id = authenticate()

#         print("Authentication successful.")

#         return await run_backfill(
#             user_id=user_id,
#             dry_run=dry_run,
#         )

#     except InvalidTokenError:
#         print(
#             "Invalid or expired access token. "
#             "Please log in again."
#         )

#         return 1

#     except PermissionError as exc:
#         print(str(exc))

#         return 1

#     except (GetPassWarning, EOFError):
#         print(
#             "Secure token input is unavailable in this terminal."
#         )

#         return 1

#     finally:
#         # Release all database connections before exiting.
#         await engine.dispose()


# if __name__ == "__main__":

#     parser = argparse.ArgumentParser(
#         description="Process pending ClarityAI documents."
#     )

#     parser.add_argument(
#         "--dry-run",
#         action="store_true",
#         help="Preview pending documents without processing them.",
#     )

#     arguments = parser.parse_args()

#     raise SystemExit(
#         asyncio.run(
#             main(
#                 dry_run=arguments.dry_run
#             )
#         )
#     )

"""Process pending PDFs belonging to an authenticated ClarityAI user."""

import argparse
import asyncio
import warnings

from getpass import GetPassWarning, getpass
from uuid import UUID

from jwt.exceptions import InvalidTokenError
from sqlalchemy import select

from app.core.config import JWTSettings
from app.core.jwt import decode_access_token

from app.db.rls import set_current_user_id
from app.db.session import AsyncSessionLocal, engine

from app.models import (
    Document,
    DocumentStatus,
    User,
)

from app.services.document_processor import process_document
from app.services.storage import get_document_path


def authenticate() -> UUID:
    """Read and verify a JWT without displaying it."""

    # Stop if the terminal cannot hide the token.
    with warnings.catch_warnings():
        warnings.simplefilter(
            "error",
            GetPassWarning,
        )

        token = getpass(
            "Enter your ClarityAI access token: "
        ).strip()

    if not token:
        raise InvalidTokenError(
            "An access token is required."
        )

    return decode_access_token(
        token,
        JWTSettings(),
    )


async def get_pending_documents(
    user_id: UUID,
) -> list[UUID]:
    """Retrieve pending document IDs for the authenticated user."""

    async with AsyncSessionLocal.begin() as db:

        user = await db.get(
            User,
            user_id,
        )

        if user is None or not user.is_active:
            raise PermissionError(
                "The account is unavailable or inactive."
            )

        # Enforce PostgreSQL row-level security.
        await set_current_user_id(
            db,
            user_id,
        )

        statement = (
            select(Document.id)
            .where(
                Document.user_id == user_id,
                Document.status == DocumentStatus.PENDING,
            )
            .order_by(
                Document.created_at.asc(),
                Document.id.asc(),
            )
        )

        result = await db.scalars(statement)

        return list(result.all())


async def run_backfill(
    user_id: UUID,
    dry_run: bool,
) -> int:
    """Process pending documents without touching completed records."""

    document_ids = await get_pending_documents(
        user_id
    )

    print()
    print("Pending documents found:", len(document_ids))

    if not document_ids:
        print("No pending documents require processing.")
        return 0

    available_documents = []

    for document_id in document_ids:

        file_path = get_document_path(
            document_id
        )

        exists = await asyncio.to_thread(
            file_path.is_file
        )

        print()
        print("Document ID:", document_id)
        print("Stored PDF available:", exists)

        if exists:
            available_documents.append(document_id)

    missing_count = (
        len(document_ids) - len(available_documents)
    )

    if dry_run:
        print()
        print("Dry run complete.")
        print("Eligible documents:", len(available_documents))
        print("Missing files:", missing_count)
        print("No database changes were made.")

        return 0

    processed_count = 0
    unsuccessful_count = 0

    # Process documents sequentially to limit resource usage.
    for index, document_id in enumerate(
        available_documents,
        start=1,
    ):
        print()
        print(
            f"Processing document "
            f"{index}/{len(available_documents)}"
        )

        print("Document ID:", document_id)

        try:
            success = await process_document(
                document_id=document_id,
                user_id=user_id,
            )

        except Exception as exc:
            # Avoid exposing database parameters or document text.
            print(
                "Processing error:",
                type(exc).__name__,
            )

            unsuccessful_count += 1

            continue

        if success:
            processed_count += 1
            print("Result: PROCESSED")

        else:
            unsuccessful_count += 1
            print("Result: FAILED or SKIPPED")

    print()
    print("Backfill summary")
    print("------------------------------")
    print("Pending documents:", len(document_ids))
    print("Successfully processed:", processed_count)
    print("Failed or skipped:", unsuccessful_count)
    print("Missing files:", missing_count)

    if unsuccessful_count or missing_count:
        return 1

    return 0


async def main(
    dry_run: bool,
) -> int:
    """Authenticate and execute the maintenance operation."""

    try:
        user_id = authenticate()

        print("Authentication successful.")

        return await run_backfill(
            user_id=user_id,
            dry_run=dry_run,
        )

    except InvalidTokenError:
        print(
            "Invalid or expired access token. "
            "Please log in again."
        )

        return 1

    except PermissionError as exc:
        print(str(exc))

        return 1

    except (GetPassWarning, EOFError):
        print(
            "Secure token input is unavailable in this terminal."
        )

        return 1

    finally:
        # Release all database connections before exiting.
        await engine.dispose()


if __name__ == "__main__":

    parser = argparse.ArgumentParser(
        description="Process pending ClarityAI documents."
    )

    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview pending documents without processing them.",
    )

    arguments = parser.parse_args()

    raise SystemExit(
        asyncio.run(
            main(
                dry_run=arguments.dry_run
            )
        )
    )
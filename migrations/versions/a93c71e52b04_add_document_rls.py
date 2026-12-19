"""Add document permissions and Row-Level Security.

Revision ID: a93c71e52b04
Revises: d78a5befd3b3
"""

from typing import Sequence, Union

from alembic import op


# Alembic revision identifiers.
revision: str = "a93c71e52b04"

down_revision: Union[str, Sequence[str], None] = (
    "d78a5befd3b3"
)

branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Configure restricted document access and ownership isolation."""

    # Enable database-level row isolation.
    op.execute(
        """
        ALTER TABLE public.documents
        ENABLE ROW LEVEL SECURITY
        """
    )

    # Apply RLS to ordinary table owners as well.
    op.execute(
        """
        ALTER TABLE public.documents
        FORCE ROW LEVEL SECURITY
        """
    )

    # Restrict document access to the transaction's current user.
    op.execute(
        """
        CREATE POLICY documents_user_isolation
        ON public.documents
        FOR ALL
        TO ragapp
        USING (
            user_id = CAST(
                NULLIF(
                    current_setting(
                        'app.current_user_id',
                        true
                    ),
                    ''
                ) AS UUID
            )
        )
        WITH CHECK (
            user_id = CAST(
                NULLIF(
                    current_setting(
                        'app.current_user_id',
                        true
                    ),
                    ''
                ) AS UUID
            )
        )
        """
    )

    # Allow reading and deleting authorized documents.
    op.execute(
        """
        GRANT SELECT, DELETE
        ON TABLE public.documents
        TO ragapp
        """
    )

    # Allow insertion of upload metadata.
    op.execute(
        """
        GRANT INSERT (
            id,
            user_id,
            original_filename,
            storage_filename,
            file_size
        )
        ON TABLE public.documents
        TO ragapp
        """
    )

    # Only ingestion-related fields may be updated.
    op.execute(
        """
        GRANT UPDATE (
            status,
            page_count,
            chunk_count,
            error_message,
            updated_at
        )
        ON TABLE public.documents
        TO ragapp
        """
    )


def downgrade() -> None:
    """Reverse the document permissions and RLS configuration."""

    op.execute(
        """
        REVOKE UPDATE (
            status,
            page_count,
            chunk_count,
            error_message,
            updated_at
        )
        ON TABLE public.documents
        FROM ragapp
        """
    )

    op.execute(
        """
        REVOKE INSERT (
            id,
            user_id,
            original_filename,
            storage_filename,
            file_size
        )
        ON TABLE public.documents
        FROM ragapp
        """
    )

    op.execute(
        """
        REVOKE SELECT, DELETE
        ON TABLE public.documents
        FROM ragapp
        """
    )

    op.execute(
        """
        DROP POLICY IF EXISTS documents_user_isolation
        ON public.documents
        """
    )

    op.execute(
        """
        ALTER TABLE public.documents
        NO FORCE ROW LEVEL SECURITY
        """
    )

    op.execute(
        """
        ALTER TABLE public.documents
        DISABLE ROW LEVEL SECURITY
        """
    )
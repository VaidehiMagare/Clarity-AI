"""create document chunks table with vector embeddings

Revision ID: e41469ea87de
Revises: a93c71e52b04
Create Date: 2026-12-19 18:06:10.272310

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from pgvector.sqlalchemy import Vector


# revision identifiers, used by Alembic.
revision: str = 'e41469ea87de'
down_revision: Union[str, Sequence[str], None] = 'a93c71e52b04'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create document chunks with ownership and RLS protection."""

    # Create the parent constraint before its referencing foreign key.
    op.create_unique_constraint(
        "uq_documents_id_user_id",
        "documents",
        ["id", "user_id"],
    )

    op.create_table('document_chunks',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('document_id', sa.Uuid(), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('chunk_index', sa.Integer(), nullable=False),
    sa.Column('page_number', sa.Integer(), nullable=False),
    sa.Column('content', sa.Text(), nullable=False),
    sa.Column('word_count', sa.Integer(), nullable=False),
    sa.Column('embedding', Vector(384), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("content ~ '[^[:space:]]'", name='ck_document_chunks_nonempty_content'),
    sa.CheckConstraint('chunk_index >= 0', name='ck_document_chunks_nonnegative_index'),
    sa.CheckConstraint('page_number > 0', name='ck_document_chunks_positive_page'),
    sa.CheckConstraint('word_count > 0', name='ck_document_chunks_positive_word_count'),
    sa.ForeignKeyConstraint(['document_id', 'user_id'], ['documents.id', 'documents.user_id'], name='fk_document_chunks_document_owner', ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('document_id', 'chunk_index', name='uq_document_chunks_document_index')
    )
    # Support user-specific chunk filtering.
    op.create_index(
        op.f("ix_document_chunks_user_id"),
        "document_chunks",
        ["user_id"],
        unique=False,
    )

    # Enable PostgreSQL Row-Level Security.
    op.execute(
        """
        ALTER TABLE public.document_chunks
        ENABLE ROW LEVEL SECURITY
        """
    )

    # Require row security for the table owner where applicable.
    op.execute(
        """
        ALTER TABLE public.document_chunks
        FORCE ROW LEVEL SECURITY
        """
    )

    # Apply the same authenticated identity used by documents.
    op.execute(
        """
        CREATE POLICY document_chunks_user_isolation
        ON public.document_chunks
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

    # Allow retrieval and removal of owned chunks.
    op.execute(
        """
        GRANT SELECT, DELETE
        ON TABLE public.document_chunks
        TO ragapp
        """
    )

    # Permit insertion of ingestion-generated chunk data.
    op.execute(
        """
        GRANT INSERT (
            id,
            document_id,
            user_id,
            chunk_index,
            page_number,
            content,
            word_count,
            embedding
        )
        ON TABLE public.document_chunks
        TO ragapp
        """
    )


def downgrade() -> None:
    """Reverse the document chunk schema changes."""

    # Remove the dependent table and its RLS policies first.
    op.drop_table("document_chunks")

    # The parent constraint can now be removed safely.
    op.drop_constraint(
        "uq_documents_id_user_id",
        "documents",
        type_="unique",
    )

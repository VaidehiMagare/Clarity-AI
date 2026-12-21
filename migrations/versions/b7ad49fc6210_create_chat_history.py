"""Add isolated conversations and ordered chat messages."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY, JSONB

revision = "b7ad49fc6210"
down_revision = "873c4b8bad38"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "conversations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("title", sa.String(80), server_default="New chat", nullable=False),
        sa.Column("document_ids", ARRAY(sa.Uuid())),
        sa.Column("mode", sa.String(10), server_default="CURRENT", nullable=False),
        sa.Column("as_of", sa.Date()),
        sa.Column("comparison_start", sa.Date()),
        sa.Column("comparison_end", sa.Date()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("id", "user_id", name="uq_conversation_owner"),
        sa.CheckConstraint("length(btrim(title)) > 0", name="ck_conversation_title"),
        sa.CheckConstraint(
            "document_ids IS NULL OR (cardinality(document_ids) <= 20 "
            "AND coalesce(array_ndims(document_ids), 1) = 1 "
            "AND array_position(document_ids, NULL) IS NULL)",
            name="ck_conversation_scope",
        ),
        sa.CheckConstraint(
            "(mode = 'CURRENT' AND as_of IS NULL AND comparison_start IS NULL "
            "AND comparison_end IS NULL) OR "
            "(mode = 'AS_OF' AND as_of IS NOT NULL AND comparison_start IS NULL "
            "AND comparison_end IS NULL) OR "
            "(mode = 'COMPARE' AND as_of IS NULL AND (comparison_start IS NULL "
            "OR comparison_end IS NULL OR comparison_start <= comparison_end))",
            name="ck_conversation_dates",
        ),
    )
    op.create_index("ix_conversations_user_updated", "conversations", ["user_id", "updated_at", "id"])
    op.create_table(
        "chat_messages",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("role", sa.String(9), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("citations", JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("has_answer", sa.Boolean()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(
            ["conversation_id", "user_id"], ["conversations.id", "conversations.user_id"],
            name="fk_message_owner", ondelete="CASCADE",
        ),
        sa.UniqueConstraint("conversation_id", "position", name="uq_message_position"),
        sa.CheckConstraint("position > 0", name="ck_message_position"),
        sa.CheckConstraint("length(btrim(content)) > 0", name="ck_message_content"),
        sa.CheckConstraint(
            "jsonb_typeof(citations) = 'array' AND "
            "((role = 'USER' AND has_answer IS NULL AND citations = '[]') OR "
            "(role = 'ASSISTANT' AND has_answer IS NOT NULL "
            "AND has_answer = (citations <> '[]')))",
            name="ck_message_evidence",
        ),
    )
    owner = "user_id = CAST(NULLIF(current_setting('app.current_user_id', true), '') AS uuid)"
    for table in ("conversations", "chat_messages"):
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE public.{table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY {table}_owner ON public.{table} FOR ALL TO ragapp "
                   f"USING ({owner}) WITH CHECK ({owner})")
        op.execute(f"REVOKE ALL ON TABLE public.{table} FROM PUBLIC, ragapp")
        op.execute(f"GRANT SELECT ON TABLE public.{table} TO ragapp")
    fields = "title, document_ids, mode, as_of, comparison_start, comparison_end"
    op.execute(f"GRANT INSERT (id, user_id, {fields}), UPDATE ({fields}, updated_at), "
               "DELETE ON TABLE public.conversations TO ragapp")
    op.execute("GRANT INSERT (id, user_id, conversation_id, position, role, content, "
               "citations, has_answer) ON TABLE public.chat_messages TO ragapp")


def downgrade():
    op.drop_table("chat_messages")
    op.drop_table("conversations")

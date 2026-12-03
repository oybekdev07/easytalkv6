"""users va translations jadvallari

Revision ID: 0001
Revises:
Create Date: 2026-11-28

Eslatma: jadval allaqachon mavjud bo'lsa (eski versiya create_all bilan yaratgan),
uni qayta yaratmaydi. Shunday qilib eski bazalar ma'lumotini yo'qotmasdan
Alembic nazoratiga o'tadi.
"""
import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    existing = set(sa.inspect(op.get_bind()).get_table_names())

    if "users" not in existing:
        op.create_table(
            "users",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("username", sa.String(50), nullable=False),
            sa.Column("email", sa.String(100), nullable=False),
            sa.Column("password", sa.String(255), nullable=False),
            sa.Column("created_at", sa.TIMESTAMP(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        )
        op.create_index("ix_users_id", "users", ["id"])
        op.create_index("ix_users_email", "users", ["email"], unique=True)

    if "translations" not in existing:
        op.create_table(
            "translations",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
            sa.Column("input_text", sa.Text(), nullable=True),
            sa.Column("translated_text", sa.Text(), nullable=True),
            sa.Column("source_lang", sa.String(10), nullable=True),
            sa.Column("target_lang", sa.String(10), nullable=True),
            sa.Column("created_at", sa.TIMESTAMP(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        )
        op.create_index("ix_translations_id", "translations", ["id"])


def downgrade() -> None:
    op.drop_table("translations")
    op.drop_table("users")

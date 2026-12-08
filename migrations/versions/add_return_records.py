"""Add persistent return records."""

from alembic import op
import sqlalchemy as sa

revision = "add_return_records"
down_revision = "f1806b96d4f0"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "return_records",
        sa.Column("return_id", sa.String(36), primary_key=True),
        sa.Column(
            "quote_id",
            sa.String(36),
            sa.ForeignKey("quotes.quote_id"),
            nullable=False,
        ),
        sa.Column("line_id", sa.String(100), nullable=False),
        sa.Column("customer_id", sa.String(100), nullable=False),
        sa.Column("branch_id", sa.String(100), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("refund_amount_minor", sa.BigInteger(), nullable=False),
        sa.Column("refunded_discount_minor", sa.BigInteger(), nullable=False),
        sa.Column("idempotency_key", sa.String(150), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint("quantity > 0", name="ck_return_quantity_positive"),
        sa.CheckConstraint(
            "refund_amount_minor >= 0",
            name="ck_return_refund_nonnegative",
        ),
        sa.CheckConstraint(
            "refunded_discount_minor >= 0",
            name="ck_return_discount_nonnegative",
        ),
        sa.UniqueConstraint(
            "idempotency_key",
            name="uq_return_idempotency_key",
        ),
    )

    op.create_index(
        "ix_return_records_quote_line",
        "return_records",
        ["quote_id", "line_id"],
    )


def downgrade():
    op.drop_index(
        "ix_return_records_quote_line",
        table_name="return_records",
    )
    op.drop_table("return_records")

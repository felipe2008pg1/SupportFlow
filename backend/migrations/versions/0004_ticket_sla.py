"""ticket SLA columns

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-11
"""
import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

# (priority, response minutes, resolution minutes) -- keep in sync with app/core/sla.py
_POLICIES = [("critical", 15, 240), ("high", 60, 480), ("medium", 240, 1440), ("low", 480, 4320)]


def upgrade() -> None:
    op.add_column("tickets", sa.Column("first_response_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("tickets", sa.Column("sla_response_due_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("tickets", sa.Column("sla_resolution_due_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "tickets",
        sa.Column("sla_paused_seconds", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column("tickets", sa.Column("sla_paused_at", sa.DateTime(timezone=True), nullable=True))

    # Backfill existing rows from their priority, then enforce NOT NULL.
    for priority, response, resolution in _POLICIES:
        op.execute(
            sa.text(
                "UPDATE tickets SET "
                "sla_response_due_at = created_at + make_interval(mins => :r), "
                "sla_resolution_due_at = created_at + make_interval(mins => :s) "
                "WHERE priority = :p"
            ).bindparams(r=response, s=resolution, p=priority)
        )
    op.alter_column("tickets", "sla_response_due_at", nullable=False)
    op.alter_column("tickets", "sla_resolution_due_at", nullable=False)
    op.create_index("ix_tickets_sla_resolution_due_at", "tickets", ["sla_resolution_due_at"])


def downgrade() -> None:
    op.drop_index("ix_tickets_sla_resolution_due_at", table_name="tickets")
    for col in (
        "sla_paused_at", "sla_paused_seconds", "sla_resolution_due_at",
        "sla_response_due_at", "first_response_at",
    ):
        op.drop_column("tickets", col)

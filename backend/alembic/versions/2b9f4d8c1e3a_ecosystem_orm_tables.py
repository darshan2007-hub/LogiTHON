"""Add relational ecosystem ORM tables

Revision ID: 2b9f4d8c1e3a
Revises: 17ace97e04ca
Create Date: 2026-12-12 17:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "2b9f4d8c1e3a"
down_revision: Union[str, Sequence[str], None] = "17ace97e04ca"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create non-destructive relational ecosystem tables."""
    op.create_table(
        "ecosystem_users",
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("role", sa.String(length=64), nullable=False),
        sa.Column("organization_name", sa.String(length=255), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("user_id"),
        sa.UniqueConstraint("email"),
    )
    op.create_index("ix_ecosystem_users_email", "ecosystem_users", ["email"], unique=True)
    op.create_index("ix_ecosystem_users_role", "ecosystem_users", ["role"], unique=False)
    op.create_index("ix_ecosystem_users_updated_at", "ecosystem_users", ["updated_at"], unique=False)

    op.create_table(
        "ecosystem_providers",
        sa.Column("provider_id", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("role", sa.String(length=64), nullable=False),
        sa.Column("category", sa.String(length=64), nullable=False),
        sa.Column("verification_status", sa.String(length=32), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("provider_id"),
    )
    op.create_index("ix_ecosystem_providers_user_id", "ecosystem_providers", ["user_id"], unique=False)
    op.create_index("ix_ecosystem_providers_role", "ecosystem_providers", ["role"], unique=False)
    op.create_index("ix_ecosystem_providers_category", "ecosystem_providers", ["category"], unique=False)
    op.create_index("ix_ecosystem_providers_verification_status", "ecosystem_providers", ["verification_status"], unique=False)

    op.create_table(
        "ecosystem_shipments",
        sa.Column("shipment_id", sa.String(length=64), nullable=False),
        sa.Column("exporter_user_id", sa.String(length=64), nullable=False),
        sa.Column("transport_mode", sa.String(length=32), nullable=False),
        sa.Column("current_milestone", sa.String(length=64), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("shipment_id"),
    )
    op.create_index("ix_ecosystem_shipments_exporter_user_id", "ecosystem_shipments", ["exporter_user_id"], unique=False)
    op.create_index("ix_ecosystem_shipments_transport_mode", "ecosystem_shipments", ["transport_mode"], unique=False)
    op.create_index("ix_ecosystem_shipments_current_milestone", "ecosystem_shipments", ["current_milestone"], unique=False)

    op.create_table(
        "ecosystem_documents",
        sa.Column("doc_id", sa.String(length=64), nullable=False),
        sa.Column("shipment_id", sa.String(length=64), nullable=False),
        sa.Column("doc_type", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("uploaded_by_user_id", sa.String(length=64), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("doc_id"),
    )
    op.create_index("ix_ecosystem_documents_shipment_id", "ecosystem_documents", ["shipment_id"], unique=False)
    op.create_index("ix_ecosystem_documents_doc_type", "ecosystem_documents", ["doc_type"], unique=False)
    op.create_index("ix_ecosystem_documents_status", "ecosystem_documents", ["status"], unique=False)

    op.create_table(
        "ecosystem_tasks",
        sa.Column("task_id", sa.String(length=64), nullable=False),
        sa.Column("shipment_id", sa.String(length=64), nullable=False),
        sa.Column("assigned_role", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("task_id"),
    )
    op.create_index("ix_ecosystem_tasks_shipment_id", "ecosystem_tasks", ["shipment_id"], unique=False)
    op.create_index("ix_ecosystem_tasks_status", "ecosystem_tasks", ["status"], unique=False)

    op.create_table(
        "ecosystem_activity",
        sa.Column("activity_id", sa.String(length=64), nullable=False),
        sa.Column("shipment_id", sa.String(length=64), nullable=False),
        sa.Column("actor_user_id", sa.String(length=64), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("activity_id"),
    )
    op.create_index("ix_ecosystem_activity_shipment_id", "ecosystem_activity", ["shipment_id"], unique=False)

    op.create_table(
        "ecosystem_records",
        sa.Column("row_id", sa.String(length=128), nullable=False),
        sa.Column("entity_type", sa.String(length=64), nullable=False),
        sa.Column("record_id", sa.String(length=64), nullable=False),
        sa.Column("shipment_id", sa.String(length=64), nullable=True),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("row_id"),
        sa.UniqueConstraint("entity_type", "record_id", name="uq_ecosystem_entity_record"),
    )
    op.create_index("ix_ecosystem_records_entity_type", "ecosystem_records", ["entity_type"], unique=False)
    op.create_index("ix_ecosystem_records_shipment_id", "ecosystem_records", ["shipment_id"], unique=False)


def downgrade() -> None:
    """Drop relational ecosystem tables."""
    op.drop_table("ecosystem_records")
    op.drop_table("ecosystem_activity")
    op.drop_table("ecosystem_tasks")
    op.drop_table("ecosystem_documents")
    op.drop_table("ecosystem_shipments")
    op.drop_table("ecosystem_providers")
    op.drop_table("ecosystem_users")

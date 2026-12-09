"""Add Docker container scope to alert rules.

Revision ID: b3c7a4d98e21
Revises: 28bca324ec01
"""

from alembic import op
import sqlalchemy as sa


revision = "b3c7a4d98e21"
down_revision = "28bca324ec01"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("rules", sa.Column("container_ids", sa.JSON(), nullable=True))
    op.execute("UPDATE rules SET container_ids = '[]' WHERE container_ids IS NULL")
    with op.batch_alter_table("rules") as batch_op:
        batch_op.alter_column("container_ids", existing_type=sa.JSON(), nullable=False)


def downgrade():
    op.drop_column("rules", "container_ids")

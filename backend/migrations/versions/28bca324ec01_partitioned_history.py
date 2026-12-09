"""Partition historical records and add hourly metric rollups.

Revision ID: 28bca324ec01
Revises: 867ea893a723
"""

from alembic import op
import sqlalchemy as sa

revision = "28bca324ec01"
down_revision = "867ea893a723"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "metric_rollups",
        sa.Column("resource_id", sa.String(36), sa.ForeignKey("resources.id"), primary_key=True),
        sa.Column("at", sa.DateTime(timezone=True), primary_key=True),
        sa.Column("values", sa.JSON(), nullable=False),
    )
    op.create_table(
        "maintenance",
        sa.Column("key", sa.String(40), primary_key=True),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
    )
    if op.get_bind().dialect.name != "postgresql":
        return
    for table in ("metrics", "logs"):
        op.execute(f"ALTER TABLE {table} RENAME TO {table}_legacy")
        if table == "metrics":
            op.execute("""CREATE TABLE metrics (
                id varchar(36) NOT NULL, resource_id varchar(36) NOT NULL REFERENCES resources(id),
                at timestamptz NOT NULL, values json NOT NULL, PRIMARY KEY(id, at)
            ) PARTITION BY RANGE (at)""")
        else:
            op.execute("""CREATE TABLE logs (
                id varchar(36) NOT NULL, server_id varchar(36) NOT NULL REFERENCES servers(id),
                container_id varchar(100) NOT NULL, at timestamptz NOT NULL, received_at timestamptz NOT NULL,
                level varchar(20) NOT NULL, message text NOT NULL, digest varchar(64) NOT NULL,
                PRIMARY KEY(id, at), UNIQUE(server_id, container_id, digest, at)
            ) PARTITION BY RANGE (at)""")
        op.execute(f"CREATE TABLE {table}_default PARTITION OF {table} DEFAULT")
        op.execute(f"INSERT INTO {table} SELECT * FROM {table}_legacy")
        op.execute(f"DROP TABLE {table}_legacy")
    op.execute("CREATE INDEX ix_metrics_resource_at ON metrics (resource_id, at)")
    op.execute("CREATE INDEX ix_metrics_at ON metrics (at)")
    op.execute("CREATE INDEX ix_logs_source_at ON logs (server_id, container_id, at)")
    op.execute("CREATE INDEX ix_logs_at ON logs (at)")
    op.execute("CREATE INDEX ix_logs_received_at ON logs (received_at)")
    # Accelerate substring search without exporting logs to another service.
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.execute("CREATE INDEX ix_logs_message_trgm ON logs USING gin (message gin_trgm_ops)")


def downgrade():
    # Preserve history when converting partitions back to ordinary tables.
    if op.get_bind().dialect.name == "postgresql":
        for table in ("metrics", "logs"):
            op.execute(f"CREATE TABLE {table}_plain (LIKE {table} INCLUDING DEFAULTS INCLUDING CONSTRAINTS)")
            op.execute(f"INSERT INTO {table}_plain SELECT * FROM {table}")
            op.execute(f"DROP TABLE {table} CASCADE")
            op.execute(f"ALTER TABLE {table}_plain RENAME TO {table}")
            op.execute(f"ALTER TABLE {table} ADD PRIMARY KEY (id)")
        op.execute("ALTER TABLE metrics ADD FOREIGN KEY (resource_id) REFERENCES resources(id)")
        op.execute("ALTER TABLE logs ADD FOREIGN KEY (server_id) REFERENCES servers(id)")
        op.execute("ALTER TABLE logs ADD UNIQUE (server_id, container_id, digest)")
        op.execute("CREATE INDEX ix_metrics_resource_at ON metrics (resource_id, at)")
        op.execute("CREATE INDEX ix_metrics_at ON metrics (at)")
        op.execute("CREATE INDEX ix_logs_source_at ON logs (server_id, container_id, at)")
        op.execute("CREATE INDEX ix_logs_at ON logs (at)")
    op.drop_table("maintenance")
    op.drop_table("metric_rollups")

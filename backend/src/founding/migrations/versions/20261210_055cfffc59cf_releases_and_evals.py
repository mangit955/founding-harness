from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "055cfffc59cf"
down_revision: str | None = "58462bba2b53"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "eval_runs",
        sa.Column("agent_id", sa.Uuid(), nullable=False),
        sa.Column("version_id", sa.Uuid(), nullable=False),
        sa.Column("dataset", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("started_by", sa.String(length=200), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("case_count", sa.Integer(), nullable=False),
        sa.Column("passed_count", sa.Integer(), nullable=False),
        sa.Column("mandatory_failed", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("report_blob_key", sa.String(length=300), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["agent_id"],
            ["agents.id"],
            name=op.f("fk_eval_runs_agent_id_agents"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["org_id"], ["orgs.id"], name=op.f("fk_eval_runs_org_id_orgs"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["version_id"],
            ["agent_versions.id"],
            name=op.f("fk_eval_runs_version_id_agent_versions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_eval_runs")),
    )
    op.create_index(op.f("ix_eval_runs_agent_id"), "eval_runs", ["agent_id"], unique=False)
    op.create_index(op.f("ix_eval_runs_org_id"), "eval_runs", ["org_id"], unique=False)
    op.create_index(op.f("ix_eval_runs_version_id"), "eval_runs", ["version_id"], unique=False)
    op.create_table(
        "releases",
        sa.Column("agent_id", sa.Uuid(), nullable=False),
        sa.Column("version_id", sa.Uuid(), nullable=False),
        sa.Column("action", sa.String(length=16), nullable=False),
        sa.Column("actor", sa.String(length=200), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["agent_id"],
            ["agents.id"],
            name=op.f("fk_releases_agent_id_agents"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["org_id"], ["orgs.id"], name=op.f("fk_releases_org_id_orgs"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["version_id"],
            ["agent_versions.id"],
            name=op.f("fk_releases_version_id_agent_versions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_releases")),
    )
    op.create_index(op.f("ix_releases_agent_id"), "releases", ["agent_id"], unique=False)
    op.create_index(op.f("ix_releases_org_id"), "releases", ["org_id"], unique=False)
    op.create_table(
        "eval_results",
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("case_id", sa.String(length=64), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("category", sa.String(length=64), nullable=False),
        sa.Column("mandatory", sa.Boolean(), nullable=False),
        sa.Column("passed", sa.Boolean(), nullable=False),
        sa.Column("sandbox", sa.String(length=64), nullable=False),
        sa.Column("checks", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("transcript", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("requests", sa.Integer(), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=False),
        sa.Column("output_tokens", sa.Integer(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["org_id"], ["orgs.id"], name=op.f("fk_eval_results_org_id_orgs"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["eval_runs.id"],
            name=op.f("fk_eval_results_run_id_eval_runs"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_eval_results")),
        sa.UniqueConstraint("run_id", "case_id", name=op.f("uq_eval_results_run_id_case_id")),
    )
    op.create_index(op.f("ix_eval_results_org_id"), "eval_results", ["org_id"], unique=False)
    op.add_column(
        "agent_versions",
        sa.Column("status", sa.String(length=16), server_default="candidate", nullable=False),
    )
    op.add_column("agent_versions", sa.Column("submitted_by", sa.String(length=200), nullable=True))
    op.add_column("agent_versions", sa.Column("approved_by", sa.String(length=200), nullable=True))
    op.add_column(
        "agent_versions", sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "agent_versions", sa.Column("export_blob_key", sa.String(length=300), nullable=True)
    )
    op.add_column("turns", sa.Column("trace_id", sa.String(length=64), nullable=True))
    op.execute(
        "UPDATE agent_versions SET status = 'approved', approved_by = 'migration', "
        "approved_at = now() "
        "WHERE id IN (SELECT live_version_id FROM agents WHERE live_version_id IS NOT NULL)"
    )
    op.execute(
        "INSERT INTO releases (id, org_id, agent_id, version_id, action, actor, reason) "
        "SELECT gen_random_uuid(), org_id, id, live_version_id, 'publish', 'migration', "
        "'Live Version before releases existed' FROM agents WHERE live_version_id IS NOT NULL"
    )


def downgrade() -> None:
    op.drop_column("turns", "trace_id")
    op.drop_column("agent_versions", "export_blob_key")
    op.drop_column("agent_versions", "approved_at")
    op.drop_column("agent_versions", "approved_by")
    op.drop_column("agent_versions", "submitted_by")
    op.drop_column("agent_versions", "status")
    op.drop_index(op.f("ix_eval_results_org_id"), table_name="eval_results")
    op.drop_table("eval_results")
    op.drop_index(op.f("ix_releases_org_id"), table_name="releases")
    op.drop_index(op.f("ix_releases_agent_id"), table_name="releases")
    op.drop_table("releases")
    op.drop_index(op.f("ix_eval_runs_version_id"), table_name="eval_runs")
    op.drop_index(op.f("ix_eval_runs_org_id"), table_name="eval_runs")
    op.drop_index(op.f("ix_eval_runs_agent_id"), table_name="eval_runs")
    op.drop_table("eval_runs")

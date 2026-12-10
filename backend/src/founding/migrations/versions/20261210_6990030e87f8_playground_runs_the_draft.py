from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "6990030e87f8"
down_revision: str | None = "055cfffc59cf"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column("conversations", "version_id", existing_type=sa.UUID(), nullable=True)
    op.alter_column("turns", "version_id", existing_type=sa.UUID(), nullable=True)
    op.create_check_constraint(
        "playground_runs_the_draft",
        "conversations",
        "(channel = 'playground') = (version_id IS NULL)",
    )


def downgrade() -> None:
    op.execute("DELETE FROM conversations WHERE channel = 'playground'")
    op.drop_constraint("playground_runs_the_draft", "conversations", type_="check")
    op.alter_column("turns", "version_id", existing_type=sa.UUID(), nullable=False)
    op.alter_column("conversations", "version_id", existing_type=sa.UUID(), nullable=False)

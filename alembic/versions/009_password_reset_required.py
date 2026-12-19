"""Require existing accounts to rotate passwords after the hardened policy."""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "009"
down_revision: Union[str, None] = "008"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
  # Existing accounts are marked for rotation. New accounts receive the false default.
  op.add_column(
    "users",
    sa.Column(
      "password_reset_required",
      sa.Boolean(),
      nullable=False,
      server_default=sa.true(),
    ),
  )
  op.alter_column(
    "users",
    "password_reset_required",
    existing_type=sa.Boolean(),
    server_default=sa.false(),
    existing_nullable=False,
  )


def downgrade() -> None:
  op.drop_column("users", "password_reset_required")

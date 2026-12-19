"""Bind authenticated users to an explicit tenant and optional center."""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "008"
down_revision: Union[str, None] = "007"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
  op.add_column("users", sa.Column("tenant_id", sa.String(64), nullable=True))
  op.add_column("users", sa.Column("center_id", sa.String(64), nullable=True))
  op.add_column(
    "users",
    sa.Column("is_platform_admin", sa.Boolean(), nullable=False, server_default=sa.false()),
  )
  op.create_index("ix_users_tenant_id", "users", ["tenant_id"])
  op.create_index("ix_users_center_id", "users", ["center_id"])
  op.create_foreign_key(
    "fk_users_tenant_id_tenants",
    "users",
    "tenants",
    ["tenant_id"],
    ["tenant_id"],
  )
  op.create_foreign_key(
    "fk_users_center_id_centers",
    "users",
    "centers",
    ["center_id"],
    ["center_id"],
  )
  op.add_column("kit_calibrations", sa.Column("tenant_id", sa.String(64), nullable=True))
  op.add_column("kit_calibrations", sa.Column("center_id", sa.String(64), nullable=True))
  op.create_index("ix_kit_calibrations_tenant_id", "kit_calibrations", ["tenant_id"])
  op.create_index("ix_kit_calibrations_center_id", "kit_calibrations", ["center_id"])


def downgrade() -> None:
  op.drop_index("ix_kit_calibrations_center_id", table_name="kit_calibrations")
  op.drop_index("ix_kit_calibrations_tenant_id", table_name="kit_calibrations")
  op.drop_column("kit_calibrations", "center_id")
  op.drop_column("kit_calibrations", "tenant_id")
  op.drop_constraint("fk_users_center_id_centers", "users", type_="foreignkey")
  op.drop_constraint("fk_users_tenant_id_tenants", "users", type_="foreignkey")
  op.drop_index("ix_users_center_id", table_name="users")
  op.drop_index("ix_users_tenant_id", table_name="users")
  op.drop_column("users", "is_platform_admin")
  op.drop_column("users", "center_id")
  op.drop_column("users", "tenant_id")

"""System user model."""

import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from parsel_diagnostics.core.database import Base


class User(Base):
  __tablename__ = "users"

  id: Mapped[uuid.UUID] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
  email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
  hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
  full_name: Mapped[str] = mapped_column(String(255), nullable=False)
  role: Mapped[str] = mapped_column(String(50), nullable=False, default="operator")
  tenant_id: Mapped[str | None] = mapped_column(ForeignKey("tenants.tenant_id"), index=True, nullable=True)
  center_id: Mapped[str | None] = mapped_column(ForeignKey("centers.center_id"), index=True, nullable=True)
  is_platform_admin: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
  password_reset_required: Mapped[bool] = mapped_column(
    Boolean, nullable=False, default=False, server_default="false"
  )
  is_active: Mapped[bool] = mapped_column(Boolean, default=True)
  created_at: Mapped[datetime] = mapped_column(
    DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
  )

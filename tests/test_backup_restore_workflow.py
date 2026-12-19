"""Regression checks for PostgreSQL backup and restore tooling."""

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_backup_script_creates_restricted_custom_format_dump_and_checksum():
  script = (ROOT / "scripts/backup_postgres.sh").read_text(encoding="utf-8")
  assert "pg_dump" in script
  assert "--format=custom" in script
  assert "chmod 600" in script
  assert "sha256sum" in script


def test_restore_script_is_explicit_and_non_destructive_to_source_database():
  script = (ROOT / "scripts/restore_postgres.sh").read_text(encoding="utf-8")
  assert 'CONFIRM_RESTORE:-' in script
  assert '!= "YES"' in script
  assert "sha256sum -c" in script
  assert 'RESTORE_DATABASE' in script
  assert 'RESTORE_DATABASE" == "$SOURCE_DATABASE"' in script
  assert "pg_restore" in script


def test_infrastructure_ci_performs_a_real_postgres_restore_drill():
  script = (ROOT / "scripts/verify_postgres_backup_restore.sh").read_text(encoding="utf-8")
  workflow = (ROOT / ".github/workflows/infrastructure-integration.yml").read_text(encoding="utf-8")
  assert "pg_dump" in script and "pg_restore" in script
  assert "alembic_version" in script
  assert "SOURCE_TABLES" in script and "RESTORE_TABLES" in script
  assert "bash scripts/verify_postgres_backup_restore.sh" in workflow
  assert "bash scripts/verify_password_rotation_migration.sh" in workflow


def test_ci_generates_dependency_audit_and_spdx_sbom():
  workflow = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
  assert "pip-audit --strict" in workflow
  assert "pip freeze --exclude-editable" in workflow
  assert "--no-deps --requirement reports/audit-requirements.txt" in workflow
  assert "anchore/sbom-action@v0" in workflow
  assert "parsel-diagnostics.spdx.json" in workflow
  assert "needs: [lint, test, security-supply-chain]" in workflow


def test_password_rotation_migration_verifies_existing_and_new_account_defaults():
  script = (ROOT / "scripts/verify_password_rotation_migration.sh").read_text(encoding="utf-8")
  assert "alembic downgrade 008" in script
  assert "alembic upgrade 009" in script
  assert 'EXISTING_FLAG" != "t"' in script
  assert 'NEW_FLAG" != "f"' in script
  assert "alembic upgrade head" in script

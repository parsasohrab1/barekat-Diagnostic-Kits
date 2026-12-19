"""Container runtime hardening regression tests."""

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_application_image_uses_a_fixed_non_root_runtime_identity():
  dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
  assert "USER 10001:10001" in dockerfile
  assert "useradd --system --uid 10001 --gid 10001" in dockerfile
  assert not any(line.strip().upper() == "USER ROOT" for line in dockerfile.splitlines())


def test_compose_initializes_bind_mount_permissions_before_api_and_worker():
  compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
  assert "data-permissions:" in compose
  assert 'user: "0:0"' in compose
  assert "chown -R 10001:10001 /data" in compose
  assert compose.count("data-permissions:\n        condition: service_completed_successfully") == 2

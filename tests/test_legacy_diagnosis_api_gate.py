"""The legacy diagnosis API must not be mounted outside development."""

from parsel_diagnostics.api import main as api_main
from parsel_diagnostics.core.config import Settings


def test_staging_does_not_mount_legacy_diagnosis_routes(monkeypatch):
    settings = Settings(
        _env_file=None,
        app_env="staging",
        auth_enabled=True,
        legacy_diagnostic_api_enabled=False,
        legacy_dss_api_enabled=False,
        debug=False,
        secret_key="staging-secret-key-that-is-unique-and-long",
        edge_bundle_secret="staging-edge-bundle-secret-that-is-unique",
        database_url="postgresql://parsel_user:unique-db-password@db.internal:5432/parsel?sslmode=verify-full",
        s3_endpoint="https://s3.internal:9000",
        offline_sync_api_url="https://api.internal/api/v1",
        s3_access_key="parsel-staging",
        s3_secret_key="unique-s3-secret",
        redis_url="rediss://:unique-redis-password@redis.internal:6379/0",
        celery_broker_url="rediss://:unique-redis-password@redis.internal:6379/1",
        celery_result_backend="rediss://:unique-redis-password@redis.internal:6379/2",
    )
    monkeypatch.setattr(api_main, "get_settings", lambda: settings)

    app = api_main.create_app()
    paths = set(app.openapi()["paths"])

    assert "/api/v1/research-models/qpcr-curve" in paths
    assert not any(path.startswith("/api/v1/diagnosis/") for path in paths)
    assert not any(path.startswith("/api/v1/panels") for path in paths)
    assert not any(path.startswith("/api/v1/cases") for path in paths)
    assert not any(path.startswith("/api/v1/reassessments") for path in paths)
    assert not any(path.startswith("/api/v1/hitl") for path in paths)

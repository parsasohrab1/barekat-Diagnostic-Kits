"""Production configuration must reject development security defaults."""

import pytest
from pydantic import ValidationError

from parsel_diagnostics.core.config import Settings


def test_development_settings_keep_local_defaults():
    settings = Settings(_env_file=None)
    assert settings.app_env == "development"
    assert settings.auth_enabled is False


def test_production_settings_reject_insecure_defaults():
    with pytest.raises(ValidationError, match="Unsafe non-development configuration"):
        Settings(_env_file=None, app_env="production")


def test_production_settings_accept_explicit_hardened_values():
    settings = Settings(
        _env_file=None,
        app_env="production",
        auth_enabled=True,
        legacy_diagnostic_api_enabled=False,
        legacy_dss_api_enabled=False,
        debug=False,
        pipeline_mode="production",
        secret_key="production-jwt-secret-value-at-least-32-chars",
        edge_bundle_secret="production-edge-secret-value-at-least-32-chars",
        database_url="postgresql://parsel:strong-password@db.internal:5432/parsel?sslmode=verify-full",
        s3_endpoint="https://s3.internal:9000",
        offline_sync_api_url="https://api.internal/api/v1",
        s3_access_key="parsel-production",
        s3_secret_key="another-production-secret",
        redis_url="rediss://:redis-password@redis.internal:6379/0",
        celery_broker_url="rediss://:redis-password@redis.internal:6379/1",
        celery_result_backend="rediss://:redis-password@redis.internal:6379/2",
    )
    assert settings.app_env == "production"
    assert settings.auth_enabled is True
    assert settings.pipeline_mode == "production"


def test_production_settings_reject_bundled_redis_password():
    with pytest.raises(ValidationError, match="Redis URLs must not use bundled development credentials"):
        Settings(
            _env_file=None,
            app_env="production",
            auth_enabled=True,
            debug=False,
            pipeline_mode="production",
            secret_key="production-jwt-secret-value-at-least-32-chars",
            edge_bundle_secret="production-edge-secret-value-at-least-32-chars",
            database_url="postgresql://parsel:strong-password@db.internal:5432/parsel?sslmode=verify-full",
            s3_access_key="parsel-production",
            s3_secret_key="another-production-secret",
            redis_url="rediss://:barekatredis@redis.internal:6379/0",
            celery_broker_url="rediss://:barekatredis@redis.internal:6379/1",
            celery_result_backend="rediss://:barekatredis@redis.internal:6379/2",
        )


def test_compose_credentials_in_shared_env_file_are_accepted(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            [
                "APP_ENV=development",
                "POSTGRES_USER=barekat",
                "POSTGRES_PASSWORD=barekat",
                "POSTGRES_DB=barekat_diagnostics",
                "REDIS_PASSWORD=barekatredis",
            ]
        ),
        encoding="utf-8",
    )

    settings = Settings(_env_file=env_file)

    assert settings.postgres_user == "barekat"
    assert settings.postgres_db == "barekat_diagnostics"
    assert settings.postgres_password.get_secret_value() == "barekat"
    assert settings.redis_password.get_secret_value() == "barekatredis"

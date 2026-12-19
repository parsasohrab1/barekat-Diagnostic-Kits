"""Central platform settings with fail-closed production validation."""

from functools import lru_cache
from typing import Literal
from urllib.parse import parse_qs, urlsplit

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        protected_namespaces=("settings_",),
    )

    # Application
    app_name: str = "parsel-diagnostics"
    app_env: Literal["development", "staging", "production"] = "development"
    debug: bool = False
    api_prefix: str = "/api/v1"

    # Auth / Security
    auth_enabled: bool = False
    legacy_diagnostic_api_enabled: bool = True
    legacy_dss_api_enabled: bool = True
    secret_key: str = "dev-secret-change-me-parsel-diagnostics"
    access_token_expire_minutes: int = 480
    audit_retention_years: int = 7

    # Lab batch controls
    require_batch_controls: bool = True
    default_pos_control_ct_max: float = 32.0
    default_neg_control_ct_min: float = 38.0

    # Pilot validation
    pilot_data_path: str = "data/pilot/pilot_qpcr.csv"

    # Upload limits
    qpcr_max_upload_bytes: int = 20 * 1024 * 1024
    qpcr_curve_manifest_path: str = "data/models/qpcr_curve/manifest.json"
    hiv_standard_manifest_path: str = "data/models/hiv_standard/manifest.json"

    # Database
    database_url: str = "postgresql://barekat:barekat@localhost:5432/barekat_diagnostics"

    # Compose interpolation values also live in .env; the app uses DATABASE_URL.
    postgres_user: str | None = None
    postgres_password: SecretStr | None = Field(default=None, exclude=True, repr=False)
    postgres_db: str | None = None

    # Redis & Celery
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/1"
    celery_result_backend: str = "redis://localhost:6379/2"
    redis_password: SecretStr | None = Field(default=None, exclude=True, repr=False)

    # Object Storage
    s3_endpoint: str = "http://localhost:9000"
    s3_access_key: str = "barekat"
    s3_secret_key: str = "barekatsecret"
    s3_bucket: str = "barekat-diagnostics"
    s3_region: str = "us-east-1"

    # Pipeline
    pipeline_mode: Literal["simulated", "production"] = "simulated"
    pipeline_work_dir: str = "/data/processed"

    # Quality Control thresholds
    qc_min_quality_score: float = 0.5
    qc_min_signal_to_noise: float = 1.2
    qc_min_amplification_efficiency: float = 0.8

    # ML Models
    model_path: str = "data/models"
    classifier_model: str = "diagnostic_classifier_v1.pkl"
    classifier_type: Literal["random_forest", "svm"] = "random_forest"
    ml_ab_test_enabled: bool = False
    ml_ab_test_challenger: str = "v2"
    ml_ab_test_traffic_pct: float = 0.1
    ml_rollback_threshold: float = 0.05

    # Drift / signal quality monitoring
    drift_psi_threshold: float = 2.0
    drift_positive_rate_threshold: float = 0.15
    signal_quality_drop_threshold: float = 0.15

    # Edge / Offline
    inference_backend: Literal["sklearn", "onnx"] = "sklearn"
    onnx_model_path: str = "data/models/diagnostic_classifier_v1.onnx"
    offline_sqlite_path: str = "data/offline/local.db"
    offline_sync_api_url: str = "http://localhost:8000/api/v1"
    edge_device_id: str = ""
    edge_center_id: str = ""
    edge_tenant_id: str = ""
    edge_sync_token: str = ""
    edge_sync_max_retries: int = 3
    edge_sync_backoff_seconds: float = 1.0
    edge_sync_timeout_seconds: int = 30
    edge_sync_batch_size: int = 50
    edge_conflict_policy: Literal["server_wins", "client_wins", "reject_duplicate"] = "reject_duplicate"
    edge_bundle_dir: str = "data/edge_bundles"
    edge_bundle_secret: str = "edge-bundle-dev-secret"
    edge_require_locked_model: bool = False
    edge_latency_sla_ms: float = 100.0
    edge_enforce_latency_sla: bool = False
    edge_benchmark_iterations: int = 50
    edge_warmup_iterations: int = 3
    edge_ort_intra_op_threads: int = 1
    edge_ort_inter_op_threads: int = 1

    # Observability
    metrics_enabled: bool = True
    log_json: bool = False
    log_level: str = "INFO"

    @model_validator(mode="after")
    def validate_production_configuration(self) -> "Settings":
        """Reject development authentication and bundled secrets outside local development."""
        if self.app_env == "development":
            return self

        problems: list[str] = []
        if not self.auth_enabled:
            problems.append("AUTH_ENABLED must be true outside development")
        if self.legacy_diagnostic_api_enabled:
            problems.append("LEGACY_DIAGNOSTIC_API_ENABLED must be false outside development")
        if self.legacy_dss_api_enabled:
            problems.append("LEGACY_DSS_API_ENABLED must be false outside development")
        if self.debug:
            problems.append("DEBUG must be false outside development")
        if len(self.secret_key) < 32 or self.secret_key == "dev-secret-change-me-parsel-diagnostics":
            problems.append("SECRET_KEY must be a unique secret of at least 32 characters")
        if len(self.edge_bundle_secret) < 32 or self.edge_bundle_secret == "edge-bundle-dev-secret":
            problems.append("EDGE_BUNDLE_SECRET must be a unique secret of at least 32 characters")
        if "barekat:barekat@" in self.database_url:
            problems.append("DATABASE_URL must not use the bundled development credentials")
        if self.s3_access_key == "barekat" or self.s3_secret_key == "barekatsecret":
            problems.append("S3 credentials must not use bundled development credentials")
        redis_urls = {
            "REDIS_URL": self.redis_url,
            "CELERY_BROKER_URL": self.celery_broker_url,
            "CELERY_RESULT_BACKEND": self.celery_result_backend,
        }
        redis_passwords = [urlsplit(value).password for value in redis_urls.values()]
        if any(password is None for password in redis_passwords):
            problems.append("Redis URLs must include authentication credentials outside development")
        if any(password == "barekatredis" for password in redis_passwords):
            problems.append("Redis URLs must not use bundled development credentials")
        for name, value in redis_urls.items():
            if urlsplit(value).scheme != "rediss":
                problems.append(f"{name} must use TLS via rediss:// outside development")

        database = urlsplit(self.database_url)
        if not database.scheme.startswith("postgresql"):
            problems.append("DATABASE_URL must use PostgreSQL outside development")
        else:
            sslmode = parse_qs(database.query).get("sslmode", [""])[0].lower()
            if sslmode not in {"require", "verify-ca", "verify-full"}:
                problems.append("DATABASE_URL must set sslmode=require, verify-ca, or verify-full")

        if urlsplit(self.s3_endpoint).scheme != "https":
            problems.append("S3_ENDPOINT must use HTTPS outside development")
        if urlsplit(self.offline_sync_api_url).scheme != "https":
            problems.append("OFFLINE_SYNC_API_URL must use HTTPS outside development")

        if self.app_env == "production":
            if self.qpcr_max_upload_bytes < 1:
                problems.append("QPCR_MAX_UPLOAD_BYTES must be greater than zero")
            if self.pipeline_mode != "production":
                problems.append("PIPELINE_MODE must be production")

        if problems:
            raise ValueError("Unsafe non-development configuration: " + "; ".join(problems))
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()

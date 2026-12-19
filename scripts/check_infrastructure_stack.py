"""End-to-end smoke checks for the Docker Compose infrastructure stack."""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
import uuid

import boto3
from botocore.client import Config
from botocore.exceptions import ClientError
from redis import Redis
from sqlalchemy import create_engine, text

from parsel_diagnostics.core.config import get_settings
from parsel_diagnostics.core.storage import StorageService
from parsel_diagnostics.tasks.celery_app import celery_app

settings = get_settings()


def check_api() -> dict:
    base = os.environ.get("API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
    url = f"{base}/api/v1/health/ready"
    deadline = time.monotonic() + 180
    last_error = None
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=4) as response:
                payload = json.loads(response.read().decode("utf-8"))
                if response.status != 200 or payload.get("status") != "healthy":
                    raise RuntimeError(f"Unexpected API readiness response: {payload}")
                return {"status": "healthy", "endpoint": "/api/v1/health/ready"}
        except (OSError, urllib.error.URLError, TimeoutError) as exc:
            last_error = str(exc)
            time.sleep(2)
    raise RuntimeError(f"API did not become ready: {last_error}")


def check_postgres() -> dict:
    engine = create_engine(
        settings.database_url,
        pool_pre_ping=True,
        connect_args={"connect_timeout": 5},
    )
    try:
        with engine.connect() as connection:
            if connection.execute(text("SELECT 1")).scalar_one() != 1:
                raise RuntimeError("PostgreSQL SELECT 1 failed")
            revision = connection.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar_one()
            table_count = connection.execute(
                text("SELECT count(*) FROM information_schema.tables WHERE table_schema='public'")
            ).scalar_one()
        return {
            "status": "healthy",
            "migration_revision": revision,
            "public_table_count": int(table_count),
        }
    finally:
        engine.dispose()


def check_redis(label: str, url: str) -> dict:
    client = Redis.from_url(url, socket_connect_timeout=5, socket_timeout=5)
    key = f"parsel:infra-check:{label}:{uuid.uuid4().hex}"
    try:
        if not client.ping():
            raise RuntimeError(f"Redis ping failed for {label}")
        client.set(key, b"round-trip-ok", ex=30)
        if client.get(key) != b"round-trip-ok":
            raise RuntimeError(f"Redis round-trip failed for {label}")
        return {"status": "healthy", "database": label}
    finally:
        client.delete(key)
        client.close()


def check_s3_storage() -> dict:
    client = boto3.client(
        "s3",
        endpoint_url=settings.s3_endpoint,
        aws_access_key_id=settings.s3_access_key,
        aws_secret_access_key=settings.s3_secret_key,
        region_name=settings.s3_region,
        config=Config(
            signature_version="s3v4",
            connect_timeout=4,
            read_timeout=4,
            retries={"max_attempts": 2},
        ),
    )
    bucket = settings.s3_bucket
    deadline = time.monotonic() + 120
    last_error = None
    while time.monotonic() < deadline:
        try:
            client.head_bucket(Bucket=bucket)
            break
        except ClientError as exc:
            code = str(exc.response.get("Error", {}).get("Code", ""))
            if code in {"404", "NoSuchBucket", "NotFound"}:
                client.create_bucket(Bucket=bucket)
                break
            last_error = code or str(exc)
            time.sleep(2)
        except Exception as exc:
            last_error = str(exc)
            time.sleep(2)
    else:
        raise RuntimeError(f"S3-compatible storage did not become ready: {last_error}")

    key = f"infra-check/{uuid.uuid4().hex}.txt"
    payload = b"Parsel Diagnostic Kits infrastructure round-trip check."
    storage = StorageService()
    try:
        uri = storage.upload_bytes(payload, key, content_type="text/plain")
        if not uri.startswith(f"s3://{bucket}/"):
            raise RuntimeError(f"StorageService used a local fallback instead of the configured S3-compatible storage: {uri}")
        if storage.download_bytes(key) != payload:
            raise RuntimeError("S3-compatible object round-trip content mismatch")
        return {
            "status": "healthy",
            "provider": "MinIO Server (Chainguard container distribution)",
            "bucket": bucket,
            "object_round_trip": True,
            "local_fallback_used": False,
        }
    finally:
        client.delete_object(Bucket=bucket, Key=key)


def check_celery_worker() -> dict:
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        replies = celery_app.control.ping(timeout=3)
        if replies:
            return {"status": "healthy", "workers_responded": len(replies)}
        time.sleep(2)
    raise RuntimeError("Celery worker did not answer control.ping")


def main() -> None:
    result = {
        "postgresql": check_postgres(),
        "redis_default": check_redis("default", settings.redis_url),
        "redis_celery_broker": check_redis("broker", settings.celery_broker_url),
        "redis_celery_result": check_redis("result", settings.celery_result_backend),
        "s3_compatible_storage": check_s3_storage(),
        "api": check_api(),
        "celery_worker": check_celery_worker(),
    }
    print(json.dumps({"status": "passed", "checks": result}, indent=2))


if __name__ == "__main__":
    main()

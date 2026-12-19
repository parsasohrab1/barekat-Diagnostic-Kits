FROM python:3.12-slim AS builder

WORKDIR /build

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential libpq-dev \
    && rm -rf /var/lib/apt/lists/*

COPY README.md pyproject.toml ./
COPY src/ src/

RUN python -m pip wheel --no-cache-dir --wheel-dir=/wheels ".[training]"


FROM python:3.12-slim AS runtime

RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid 10001 --create-home --home-dir /home/app app \
    && apt-get update && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY --from=builder /wheels /wheels
RUN pip install --no-cache-dir --no-index --find-links=/wheels parsel-diagnostics \
    && rm -rf /wheels

COPY --chown=10001:10001 alembic/ alembic/
COPY --chown=10001:10001 alembic.ini .
COPY --chown=10001:10001 static/ static/

RUN mkdir -p /data && chown -R 10001:10001 /data

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

EXPOSE 8000

USER 10001:10001

CMD ["uvicorn", "parsel_diagnostics.api.main:app", "--host", "0.0.0.0", "--port", "8000"]

FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_DEFAULT_TIMEOUT=120 \
    PIP_RETRIES=10
WORKDIR /app
# The base image ships an older pip with known advisories (pip-audit, Phase 6).
RUN pip install --upgrade "pip>=26.2"
RUN useradd --create-home --uid 1000 fueltrack \
    && mkdir -p /data/uploads && chown fueltrack:fueltrack /data/uploads

# --- dev: includes test/lint tools; source is bind-mounted by docker-compose ---
FROM base AS dev
COPY pyproject.toml ./
RUN mkdir app && touch app/__init__.py && pip install -e ".[dev]" && rm -rf app
COPY . .
USER fueltrack
# The API is only reachable through nginx, so its X-Forwarded-For is trusted (client IP in audit log).
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload", "--proxy-headers", "--forwarded-allow-ips=*"]

# --- prod: runtime dependencies only, non-root ---
FROM base AS prod
COPY pyproject.toml ./
COPY app ./app
RUN pip install .
COPY alembic.ini ./
COPY migrations ./migrations
# Operational commands: create_admin, grant_app_role (seed_dev refuses to run in production).
COPY scripts ./scripts
USER fueltrack
EXPOSE 8000
# Only nginx reaches the API (internal network), and nginx overwrites X-Forwarded-For with
# the real client address, so trusting the header is safe. Two workers suit the pilot VM.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2", "--proxy-headers", "--forwarded-allow-ips=*", "--no-server-header"]

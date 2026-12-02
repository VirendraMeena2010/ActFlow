# ActFlow Backend - Multi-stage Dockerfile
# Stage 1: Install dependencies
FROM python:3.12-slim AS deps

WORKDIR /app

# Install system dependencies needed for building Python wheels
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    curl \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

# Install uv for dependency management
COPY --from=ghcr.io/astral-sh/uv:0.11.19 /uv /uvx /bin/

# Copy dependency files
COPY pyproject.toml uv.lock ./
COPY README.md ./
COPY backend/pyproject.toml ./backend/pyproject.toml

# Install production dependencies only
ENV UV_COMPILE_BYTECODE=1
RUN uv sync --locked --no-dev --no-install-workspace --package actflow-backend

# Stage 2: Runtime
FROM python:3.12-slim AS runtime

WORKDIR /app/backend

# Install runtime system dependencies (libpq for PostgreSQL client)
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 \
    && rm -rf /var/lib/apt/lists/*

# Create non-root user
RUN groupadd --gid 10001 actflow && useradd --uid 10001 --gid actflow \
    --no-create-home --shell /sbin/nologin actflow

# Copy installed dependencies from deps stage
COPY --from=deps --chown=actflow:actflow /app/.venv /app/.venv

# Copy application code
COPY --chown=actflow:actflow backend/alembic.ini ./
COPY --chown=actflow:actflow backend/migrations ./migrations
COPY --chown=actflow:actflow backend/app ./app

# Switch to non-root user
USER actflow

# Environment variables
ENV PATH="/app/.venv/bin:$PATH"
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV ENVIRONMENT=production
ENV ACTFLOW_ENV_FILE_DISABLED=1
ENV HOME=/tmp

# Expose application port
EXPOSE 8000

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=30s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health/live', timeout=5)" || exit 1

# Start the application
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--timeout-graceful-shutdown", "35"]

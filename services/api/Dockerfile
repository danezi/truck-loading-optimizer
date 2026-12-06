# syntax=docker/dockerfile:1
# Container image of the TLO API. Build from the repository root (the uv workspace):
#   docker build -f services/api/Dockerfile -t tlo-api .
#
# Two stages: the build stage resolves the locked dependencies with uv, the runtime stage only
# contains the virtual environment and runs as an unprivileged user.

ARG PYTHON_IMAGE=python:3.12-slim-bookworm
ARG UV_IMAGE=ghcr.io/astral-sh/uv:0.13.10

FROM ${UV_IMAGE} AS uv

FROM ${PYTHON_IMAGE} AS build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv
WORKDIR /src
# Workspace metadata first so dependency layers are cached when only source code changes.
COPY pyproject.toml uv.lock README.md LICENSE ./
COPY packages/domain/pyproject.toml packages/domain/
COPY packages/engine/pyproject.toml packages/engine/
COPY packages/validator/pyproject.toml packages/validator/
COPY services/api/pyproject.toml services/api/
RUN uv sync --locked --no-dev --package tlo-api --no-install-workspace
COPY packages packages
COPY services/api services/api
# --no-editable copies the workspace packages into the venv, so the runtime stage needs no source.
RUN uv sync --locked --no-dev --package tlo-api --no-editable

FROM ${PYTHON_IMAGE} AS runtime
LABEL org.opencontainers.image.title="tlo-api" \
      org.opencontainers.image.description="Truck Loading Optimizer API" \
      org.opencontainers.image.source="https://github.com/danezi/truck-loading-optimizer" \
      org.opencontainers.image.licenses="LicenseRef-Proprietary"
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app
COPY --from=build /opt/venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
USER 10001
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)"]
# --no-access-log: the API writes its own request log without query strings or client
# addresses (ADR-0026).
CMD ["uvicorn", "tlo_api.main:create_app", "--factory", "--no-access-log", "--host", "0.0.0.0", "--port", "8000"]

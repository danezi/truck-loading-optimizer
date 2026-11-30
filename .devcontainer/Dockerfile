# Development container: Python 3.12 + uv. Node and Docker come from devcontainer features.
FROM ghcr.io/astral-sh/uv:0.13.10 AS uv

FROM mcr.microsoft.com/devcontainers/python:1-3.12-bookworm
COPY --from=uv /uv /uvx /usr/local/bin/
# Keep the virtual environment inside the container (fast, and never mixed with a Windows .venv
# from the host checkout).
ENV UV_PROJECT_ENVIRONMENT=/home/vscode/.venv \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never
# The base image ships a Yarn apt source whose signing key is missing, which makes every
# `apt-get update` fail (including the docker-in-docker feature install). The project uses pnpm,
# so the source is simply removed.
RUN rm -f /etc/apt/sources.list.d/yarn.list

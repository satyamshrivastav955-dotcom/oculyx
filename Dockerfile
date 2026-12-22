# syntax=docker/dockerfile:1
# Oculyx in a container. The default build uses only the processor: enough for the dashboard and for recorded
# videos, too slow for a live camera. `--build-arg ML_GROUP=ml` adds CUDA and the vision model for an NVIDIA
# graphics card. See docs/USER_GUIDE.md.

FROM node:24-slim AS dashboard
WORKDIR /src/apps/dashboard
COPY apps/dashboard/package.json apps/dashboard/package-lock.json ./
RUN npm ci
COPY apps/dashboard ./
RUN npm run build

FROM python:3.12-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.12 /uv /bin/uv
ARG ML_GROUP=ml-cpu
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
WORKDIR /app
COPY pyproject.toml uv.lock ./
COPY packages ./packages
COPY --from=dashboard /src/packages/oculyx-api/src/oculyx/api/static ./packages/oculyx-api/src/oculyx/api/static
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-editable --group "$ML_GROUP"

FROM python:3.12-slim
RUN useradd --uid 1000 --create-home oculyx && mkdir /data && chown oculyx /data
WORKDIR /app
COPY --from=build /app/.venv ./.venv
COPY bench/downloads.toml ./bench/downloads.toml
# Inside a container the API must listen on every address, so it always asks for an access token.
ENV PATH=/app/.venv/bin:$PATH \
    HF_HUB_OFFLINE=1 \
    MPLCONFIGDIR=/tmp/matplotlib \
    OCULYX_API_HOST=0.0.0.0 \
    OCULYX_STORAGE_DATA_DIR=/data
USER oculyx
VOLUME /data
EXPOSE 8780
HEALTHCHECK --start-period=30s CMD ["python", "-c", "import urllib.request as r; r.urlopen('http://127.0.0.1:8780/healthz', timeout=3)"]
CMD ["oculyx", "serve"]

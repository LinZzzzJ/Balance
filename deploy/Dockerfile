FROM node:24-bookworm-slim AS web
WORKDIR /build
COPY web/package*.json web/
RUN npm --prefix web ci
COPY web web
RUN npm --prefix web run build

FROM python:3.12-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends restic ca-certificates && rm -rf /var/lib/apt/lists/* \
    && useradd --uid 10001 --create-home fittrack
WORKDIR /app
COPY pyproject.toml README.zh-CN.md requirements-runtime.lock ./
COPY src src
COPY --from=web /build/src/fittrack/static src/fittrack/static
# Runtime-only Linux installation, no Windows PyInstaller build dependencies.
RUN pip install --no-cache-dir -r requirements-runtime.lock && pip install --no-cache-dir --no-deps .
USER 10001:10001
ENV PYTHONDONTWRITEBYTECODE=1 FITTRACK_DATA_ROOT=/data
EXPOSE 8788
CMD ["python", "-B", "-m", "fittrack.server_entry"]

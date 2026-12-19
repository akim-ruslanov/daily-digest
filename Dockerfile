FROM node:22-slim AS web-builder

WORKDIR /web

COPY web/package.json web/package-lock.json ./
RUN npm ci

COPY web/ ./
RUN npm run build -- --outDir /web/dist


FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOST=0.0.0.0 \
    PORT=8790 \
    DAILY_REPORT_CONFIG=/app/config/sources.json \
    DAILY_REPORT_DATA_DIR=/data \
    DAILY_REPORT_SITE_DIR=/app/site

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --system --uid 10001 --no-create-home app

COPY config ./config
COPY scripts ./scripts
COPY --from=web-builder /web/dist ./site

RUN mkdir -p /data/reports \
    && chown -R app:app /app /data

USER app

EXPOSE 8790

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD sh -c 'curl -fsS "http://127.0.0.1:${PORT:-8790}/health" >/dev/null || exit 1'

CMD ["python3", "scripts/serve.py"]

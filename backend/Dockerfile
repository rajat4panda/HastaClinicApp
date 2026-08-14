# ─────────────────────────────────────────────────────────────────────────────
#  HASTA Backend — Multi-stage Dockerfile
#  Stages: base → builder → development → production
# ─────────────────────────────────────────────────────────────────────────────

FROM python:3.12-slim AS base
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libpq-dev \
    curl \
    libpango-1.0-0 \
    libpangoft2-1.0-0 \
    libffi-dev \
    && rm -rf /var/lib/apt/lists/*

# ── Builder (compile wheels) ─────────────────────────────────────────────────
FROM base AS builder
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir --prefix=/install -r requirements.txt

# ── Development ───────────────────────────────────────────────────────────────
FROM base AS development
COPY --from=builder /install /usr/local
COPY . .
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload", "--log-level", "debug"]

# ── Production ────────────────────────────────────────────────────────────────
FROM base AS production
COPY --from=builder /install /usr/local
RUN useradd -m -u 1000 hasta && chown -R hasta:hasta /app
USER hasta
COPY --chown=hasta:hasta . .
EXPOSE 8000
CMD ["uvicorn", "app.main:app", \
     "--host", "0.0.0.0", \
     "--port", "8000", \
     "--workers", "2", \
     "--access-log", \
     "--log-level", "info"]

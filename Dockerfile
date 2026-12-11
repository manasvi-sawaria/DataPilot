# Live demo image (e.g. for Render): the React app and the API in one container, SQL only.
#   docker build -t data-agent .
#   docker run --env-file .env -e DB_SSLMODE=require -p 8000:8000 data-agent

# ---- 1. Build the React app ----
FROM node:22-slim AS frontend
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
# Empty, so the app calls the API on its own origin
ENV VITE_API_URL=""
RUN npm run build

# ---- 2. Python app ----
FROM python:3.12-slim
# Same uv version as used locally, so builds are repeatable
COPY --from=ghcr.io/astral-sh/uv:0.9.18 /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH" \
    ETL_ENABLED=false

WORKDIR /app

# Dependencies first, so code changes don't reinstall them
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

COPY . .
COPY --from=frontend /app/frontend/dist ./frontend/dist

# Run as a non-root user that can't change the code
RUN useradd --create-home --uid 10001 app
USER app

EXPOSE 8000
# Render sets PORT for the web server. config.py also accepts "port" (any case) as the database
# port, so PORT is removed before Python starts; set DB_PORT for the database instead.
# One worker: the conversation memory lives in this process.
CMD ["sh", "-c", "APP_PORT=${PORT:-8000}; unset PORT; exec uvicorn api.main:app --host 0.0.0.0 --port $APP_PORT --workers 1"]

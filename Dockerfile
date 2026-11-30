FROM node:24.15-slim AS frontend
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json frontend/.npmrc ./
RUN npm ci
COPY frontend/ ./
RUN npx --no vite build

FROM python:3.12-slim AS app
COPY --from=ghcr.io/astral-sh/uv:0.12.20 /uv /bin/
WORKDIR /app
# Fail on a Python mismatch instead of downloading another interpreter.
ENV UV_PYTHON_DOWNLOADS=never
COPY pyproject.toml uv.lock ./
COPY src ./src
RUN uv sync --frozen --no-dev --no-editable
ENV PATH="/app/.venv/bin:$PATH"
USER 1000:1000

# The app plus the built rules editor; `make ui-image`. The last stage, so a plain
# `docker build` gives this one; `make image` targets `app`.
FROM app AS ui
COPY --from=frontend /frontend/dist /app/static

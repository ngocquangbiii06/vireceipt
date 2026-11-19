FROM python:3.12-slim AS base

COPY --from=ghcr.io/astral-sh/uv:0.12.23 /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
ENV PATH="/app/.venv/bin:$PATH"

FROM base AS review
RUN uv sync --locked --group label --no-dev

FROM base AS api
RUN uv sync --locked --group api --group storage --no-dev
CMD ["uvicorn", "vireceipt.demo_extractor:create_demo_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]

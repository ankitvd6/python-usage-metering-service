FROM python:3.12-slim-bookworm

WORKDIR /app
ENV UV_LINK_MODE=copy \
    PATH="/app/.venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN pip install --no-cache-dir uv==0.8.13 \
    && useradd --uid 10001 --no-create-home usage

COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev

COPY usage_metering ./usage_metering
USER usage
EXPOSE 8000

CMD ["uvicorn", "usage_metering.api:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]

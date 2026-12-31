FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
COPY src src
COPY demo demo
RUN uv sync --locked --no-dev --no-editable && mkdir data && chown 10001 data
ENV PATH="/app/.venv/bin:$PATH" TRANSITWATCH_DB=/app/data/transitwatch.db
USER 10001
CMD ["python", "demo/run.py"]

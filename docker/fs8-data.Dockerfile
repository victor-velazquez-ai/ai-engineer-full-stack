# syntax=docker/dockerfile:1

FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

COPY --from=ghcr.io/astral-sh/uv:0.13.16@sha256:492bbd8e3e2c99944a4c1d7b27710e89394d969552b744997797029223094c09 /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH="/work/.venv/bin:$PATH" \
    PYTHONPATH="/work/src:/work" \
    PYTHONIOENCODING="utf-8"

WORKDIR /work
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-install-project

COPY README.md ./
COPY scripts ./scripts
COPY src ./src
COPY data ./data
COPY tests ./tests
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-editable

CMD ["python", "scripts/run_fs8_pipeline.py", "--root", "/tmp/fs8"]

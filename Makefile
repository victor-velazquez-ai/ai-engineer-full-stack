.PHONY: sync run test check

sync:
	uv sync --frozen

run:
	uv run --frozen fastapi dev src/criba_intake/main.py

test:
	uv run --frozen pytest -m "not live and not challenge and not postgres"

check:
	uv run --frozen python scripts/check.py

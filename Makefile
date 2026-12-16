.PHONY: sync run test check docker-secret docker-up docker-down

sync:
	uv sync --frozen

run:
	uv run --frozen fastapi dev src/criba_intake/main.py

test:
	uv run --frozen pytest -m "not live and not challenge and not postgres"

check:
	uv run --frozen python scripts/check.py

docker-secret:
	@python -c "from pathlib import Path; import secrets; p=Path('.secrets/jwt_active'); p.parent.mkdir(parents=True, exist_ok=True); p.write_text(secrets.token_urlsafe(48), encoding='utf-8') if not p.exists() else None"

docker-up: docker-secret
	docker compose build api
	docker compose up -d --wait --no-build

docker-down:
	docker compose down

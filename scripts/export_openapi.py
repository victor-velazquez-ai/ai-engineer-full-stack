"""Congela el contrato OpenAPI generado por la app."""

from __future__ import annotations

import json
from pathlib import Path

from criba_intake.main import app


ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    destination = ROOT / "docs" / "fs1" / "contrato-openapi.json"
    destination.write_text(
        json.dumps(app.openapi(), ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(destination.relative_to(ROOT))


if __name__ == "__main__":
    main()

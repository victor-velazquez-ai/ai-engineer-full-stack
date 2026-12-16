from __future__ import annotations

import os
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Literal, cast

from dotenv import dotenv_values


# En un checkout la raíz está tres carpetas arriba de este archivo. Instalado (como en la
# imagen de Docker) el paquete vive en site-packages: ahí CRIBA_ROOT dice dónde está la raíz.
REPO_ROOT = Path(os.environ.get("CRIBA_ROOT") or Path(__file__).resolve().parents[3])
REPO_ENV_FILE = REPO_ROOT / ".env"
MODEL_KEY_ENV = "OPENAI_" + "API_KEY"


def _configuration() -> dict[str, str]:
    file_values = {
        key: value
        for key, value in dotenv_values(REPO_ENV_FILE).items()
        if value is not None
    }
    return file_values | os.environ


@dataclass(frozen=True, slots=True)
class Settings:
    model_mode: Literal["fake", "openai"] = "fake"
    model_id: str = "gpt-6-luna"
    model_timeout_seconds: float = 20.0
    cost_limit_usd: Decimal = Decimal("1.50")
    data_dir: Path = REPO_ROOT / "data" / "fs1"
    ledger_path: Path = REPO_ROOT / "local" / "cost-ledger.jsonl"
    cors_origins: tuple[str, ...] = (
        "http://127.0.0.1:3000",
        "http://localhost:3000",
    )

    @classmethod
    def from_env(cls) -> Settings:
        configuration = _configuration()
        raw_mode = configuration.get("CRIBA_MODEL_MODE", "fake").lower()
        if raw_mode not in {"fake", "openai"}:
            raise ValueError("CRIBA_MODEL_MODE must be fake or openai")
        return cls(
            model_mode=cast(Literal["fake", "openai"], raw_mode),
            model_id=configuration.get("CRIBA_MODEL_ID", "gpt-6-luna"),
            model_timeout_seconds=float(configuration.get("CRIBA_MODEL_TIMEOUT_SECONDS", "20")),
            cost_limit_usd=Decimal(configuration.get("CRIBA_COST_LIMIT_USD", "1.50")),
            data_dir=Path(configuration.get("CRIBA_DATA_DIR", str(REPO_ROOT / "data" / "fs1"))),
            ledger_path=Path(
                configuration.get("CRIBA_LEDGER_PATH", str(REPO_ROOT / "local" / "cost-ledger.jsonl"))
            ),
            cors_origins=tuple(
                origin.strip()
                for origin in configuration.get(
                    "CRIBA_CORS_ORIGINS",
                    "http://127.0.0.1:3000,http://localhost:3000",
                ).split(",")
                if origin.strip()
            ),
        )

    def model_api_key(self) -> str:
        api_key = _configuration().get(MODEL_KEY_ENV, "").strip()
        if not api_key:
            raise RuntimeError(f"Falta {MODEL_KEY_ENV} en el entorno o en .env")
        return api_key

    def public_view(self) -> dict[str, object]:
        return {
            "model_mode": self.model_mode,
            "model_id": self.model_id,
            "model_timeout_seconds": self.model_timeout_seconds,
            "cost_limit_usd": str(self.cost_limit_usd),
            "secret": "[REDACTADO]",
        }

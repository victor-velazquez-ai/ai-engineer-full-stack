from __future__ import annotations

import os
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Literal, cast


REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_KEY_FILE = REPO_ROOT.parent / "AI-academy-n-coach" / "local" / "openai-clave.txt"


@dataclass(frozen=True, slots=True)
class Settings:
    model_mode: Literal["fake", "openai"] = "fake"
    model_id: str = "gpt-6-luna"
    model_timeout_seconds: float = 20.0
    cost_limit_usd: Decimal = Decimal("1.50")
    data_dir: Path = REPO_ROOT / "data" / "fs1"
    ledger_path: Path = REPO_ROOT / "local" / "cost-ledger.jsonl"
    key_file: Path = DEFAULT_KEY_FILE

    @classmethod
    def from_env(cls) -> Settings:
        raw_mode = os.getenv("CRIBA_MODEL_MODE", "fake").lower()
        if raw_mode not in {"fake", "openai"}:
            raise ValueError("CRIBA_MODEL_MODE must be fake or openai")
        return cls(
            model_mode=cast(Literal["fake", "openai"], raw_mode),
            model_id=os.getenv("CRIBA_MODEL_ID", "gpt-6-luna"),
            model_timeout_seconds=float(os.getenv("CRIBA_MODEL_TIMEOUT_SECONDS", "20")),
            cost_limit_usd=Decimal(os.getenv("CRIBA_COST_LIMIT_USD", "1.50")),
            data_dir=Path(os.getenv("CRIBA_DATA_DIR", str(REPO_ROOT / "data" / "fs1"))),
            ledger_path=Path(os.getenv("CRIBA_LEDGER_PATH", str(REPO_ROOT / "local" / "cost-ledger.jsonl"))),
            key_file=Path(os.getenv("CRIBA_OPENAI_KEY_FILE", str(DEFAULT_KEY_FILE))),
        )

    def openai_api_key(self) -> str:
        environment_key = os.getenv("OPENAI_API_KEY", "").strip()
        if environment_key:
            return environment_key
        if self.key_file.is_file():
            file_key = self.key_file.read_text(encoding="utf-8").strip()
            if file_key:
                return file_key
        raise RuntimeError("Falta OPENAI_API_KEY o el archivo local de clave")

    def public_view(self) -> dict[str, object]:
        return {
            "model_mode": self.model_mode,
            "model_id": self.model_id,
            "model_timeout_seconds": self.model_timeout_seconds,
            "cost_limit_usd": str(self.cost_limit_usd),
            "secret": "[REDACTADO]",
        }

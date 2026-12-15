"""Puerta live: valida los tres CVs sintéticos bajo ledger antes de grabar."""

from __future__ import annotations

import argparse
import asyncio
import json
import time
from decimal import Decimal
from pathlib import Path

from criba_intake.core.config import Settings
from criba_intake.demos.common import CapturePackage, ledger_snapshot
from criba_intake.providers.errors import ProviderError, ProviderQuotaExceeded
from criba_intake.providers.openai_provider import OpenAIModelProvider


REQUIRED_FIELDS = {
    "full_name",
    "email",
    "phone",
    "location",
    "current_title",
    "years_experience",
    "skills",
}


async def run_gate(capture_dir: Path) -> int:
    settings = Settings.from_env()
    command = f'uv run --frozen python scripts/live_gate.py --capture-dir "{capture_dir.resolve()}"'
    package = CapturePackage("api-2-3-openai-gate", capture_dir, command)
    gold = json.loads((settings.data_dir / "gold.json").read_text(encoding="utf-8"))
    before = ledger_snapshot()
    provider = OpenAIModelProvider(settings)
    results = []
    failure: dict[str, str] | None = None
    try:
        for item in gold["documents"].values():
            pdf = (settings.data_dir / item["filename"]).read_bytes()
            started_ns = time.perf_counter_ns()
            profile = await provider.extract_profile(pdf)
            latency_ns = time.perf_counter_ns() - started_ns
            dumped = profile.model_dump()
            results.append(
                {
                    "filename": item["filename"],
                    "label": "CV SINTÉTICO · CASO FICTICIO",
                    "model": provider.model_id,
                    "latency_ns": latency_ns,
                    "required_fields_present": sorted(REQUIRED_FIELDS.intersection(dumped)),
                    "required_fields_total": len(REQUIRED_FIELDS),
                    "valid": REQUIRED_FIELDS == set(dumped),
                    "profile": dumped,
                }
            )
    except ProviderQuotaExceeded:
        failure = {"type": "insufficient_quota", "message": "Puerta live pendiente por saldo."}
    except ProviderError as exc:
        failure = {"type": type(exc).__name__, "message": "Puerta live no aprobada; error sanitizado."}
    finally:
        await provider.aclose()
    after = ledger_snapshot()
    cost = str(Decimal(str(after["spent_usd"])) - Decimal(str(before["spent_usd"])))
    passed = len(results) == 3 and all(result["valid"] for result in results) and failure is None
    gate = {
        "passed": passed,
        "documents_expected": 3,
        "documents_valid": sum(1 for result in results if result["valid"]),
        "results": results,
        "failure": failure,
        "cache_policy": "Cada resultado corresponde a una llamada real nueva; no se reutilizó caché como corrida.",
    }
    package.json("quality-gate.json", gate)
    package.json("ledger-snapshot.json", after)
    if passed:
        stdout = "\n".join(
            [
                "PUERTA LIVE OPENAI: APROBADA",
                "CVs sintéticos válidos: 3/3",
                f"Modelo devuelto: {provider.model_id}",
                f"Costo exacto de la puerta: US${cost}",
            ]
        )
    else:
        stdout = "\n".join(
            [
                "PUERTA LIVE OPENAI: PENDIENTE",
                f"CVs sintéticos válidos: {len(results)}/3",
                f"Motivo sanitizado: {failure['type'] if failure else 'validación'}",
                f"Costo exacto de la puerta: US${cost}",
            ]
        )
    package.finish(
        stdout,
        provider="openai",
        model_id=provider.model_id,
        cost_usd=cost,
        latency_ns=sum(result["latency_ns"] for result in results),
    )
    return 0 if passed else 3


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--capture-dir", required=True, type=Path)
    args = parser.parse_args()
    raise SystemExit(asyncio.run(run_gate(args.capture_dir)))


if __name__ == "__main__":
    main()

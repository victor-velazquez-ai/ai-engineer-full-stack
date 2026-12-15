from __future__ import annotations

import argparse
import os
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import httpx

from criba_intake.api.dependencies import get_repository, reset_dependencies
from criba_intake.demos.common import (
    CapturePackage,
    actual_http_server,
    capture_sse_arrivals,
    command_for,
    ledger_snapshot,
    traced_request,
)
from criba_intake.domain.models import ExtractionRead


def _preload_extraction() -> None:
    repository = get_repository()
    record = repository.get_cv("cv-meridian-diana", "meridian-logistics")
    assert record is not None
    profile = repository.gold_profile(record.sha256)
    assert profile is not None
    repository.save_extraction(
        ExtractionRead(
            id="ext-cv-meridian-diana",
            cv_id="cv-meridian-diana",
            provider="fake",
            model="fixture-preload",
            profile=profile,
            created_at=datetime.now(UTC),
        )
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--provider", choices=["fake", "openai"], default="fake")
    parser.add_argument("--capture-dir", required=True, type=Path)
    args = parser.parse_args()
    os.environ["CRIBA_MODEL_MODE"] = args.provider
    reset_dependencies()
    _preload_extraction()
    package = CapturePackage("api-2-4", args.capture_dir, command_for("api_2_4", args.capture_dir, args.provider))
    before = ledger_snapshot()
    with actual_http_server(reset_state=False) as base_url:
        arrivals = capture_sse_arrivals(
            base_url,
            "/cvs/cv-meridian-diana/resumen/stream",
            ("sofia", "sofia1234"),
        )
    after = ledger_snapshot()
    cost = (
        "0"
        if args.provider == "fake"
        else str(Decimal(str(after["spent_usd"])) - Decimal(str(before["spent_usd"])))
    )
    package.json("stream-timings.json", arrivals)
    if args.provider == "openai":
        package.json("ledger-snapshot.json", after)
    events = arrivals["events"]
    meta = next((event for event in events if event.get("event") == "meta"), {})
    model_id = meta.get("data", {}).get("model", "gpt-6-luna" if args.provider == "openai" else "fake-sha256-v1")
    done = any(event.get("event") == "done" for event in events)
    errored = next((event for event in events if event.get("event") == "error"), None)
    if args.provider == "fake":
        headline = "SIMULACIÓN · MODELO FALSO · SSE HTTP REAL"
    else:
        headline = "OPENAI · SSE HTTP REAL" if done else "OPENAI · STREAM REAL NO COMPLETADO"
    stdout = "\n".join(
        [
            headline,
            f"HTTP -> {arrivals['status_code']} {arrivals['response_headers'].get('content-type')}",
            f"Eventos recibidos: {len(events)}",
            f"Secuencia: {' -> '.join(event.get('event', '?') for event in events)}",
            f"Cierre done: {done}",
            f"Error sanitizado: {errored.get('data', {}).get('code') if errored else 'ninguno'}",
            f"Costo exacto: US${cost}",
        ]
    )
    latency_ns = events[-1]["arrival_offset_ns"] if events else 0
    package.finish(stdout, provider=args.provider, model_id=str(model_id), cost_usd=cost, latency_ns=latency_ns)


if __name__ == "__main__":
    main()

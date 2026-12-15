from __future__ import annotations

import argparse
import os
from collections.abc import AsyncIterator
from decimal import Decimal
from pathlib import Path

from fastapi.testclient import TestClient

from criba_intake.api.dependencies import get_model_provider, reset_dependencies
from criba_intake.demos.common import CapturePackage, command_for, ledger_snapshot, test_client, traced_request
from criba_intake.domain.models import CandidateProfile
from criba_intake.main import app
from criba_intake.providers.errors import ProviderTimeout


class TimeoutProvider:
    provider_name = "fake"
    model_id = "fake-timeout"

    async def extract_profile(self, pdf: bytes) -> CandidateProfile:
        del pdf
        raise ProviderTimeout("detalle interno que no debe salir")

    async def stream_summary(self, profile: CandidateProfile) -> AsyncIterator[str]:
        del profile
        raise ProviderTimeout("detalle interno")
        yield ""

    async def aclose(self) -> None:
        return None


async def timeout_provider_override():
    yield TimeoutProvider()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--provider", choices=["fake", "openai"], default="fake")
    parser.add_argument("--capture-dir", required=True, type=Path)
    args = parser.parse_args()
    os.environ["CRIBA_MODEL_MODE"] = args.provider
    reset_dependencies()
    package = CapturePackage("api-2-3", args.capture_dir, command_for("api_2_3", args.capture_dir, args.provider))
    before = ledger_snapshot()
    with test_client() as client:
        response, extraction_trace = traced_request(
            client,
            "POST",
            "/cvs/cv-meridian-diana/extracciones",
            request_id=f"api-2-3-{args.provider}",
            auth=("sofia", "sofia1234"),
            request_summary={"file": "CV SINTÉTICO Diana Ortiz", "provider": args.provider},
        )
    after = ledger_snapshot()
    traces = [extraction_trace]
    if args.provider == "fake":
        reset_dependencies()
        app.dependency_overrides[get_model_provider] = timeout_provider_override
        try:
            with TestClient(app) as client:
                timeout_response, timeout_trace = traced_request(
                    client,
                    "POST",
                    "/cvs/cv-meridian-diana/extracciones",
                    request_id="api-2-3-timeout",
                    auth=("sofia", "sofia1234"),
                    request_summary={"provider": "fake-timeout", "expected_mapping": 504},
                )
                traces.append(timeout_trace)
        finally:
            app.dependency_overrides.clear()
            reset_dependencies()
        package.json("extraction.json", response.json())
        stdout = "\n".join(
            [
                "SIMULACIÓN · MODELO FALSO",
                f"Extracción estructurada -> {response.status_code}",
                f"Candidata: {response.json()['profile']['full_name']}",
                f"Timeout simulado y sanitizado -> {timeout_response.status_code}",
                "Costo: US$0 (sin red)",
            ]
        )
        model_id = "fake-sha256-v1"
        cost = "0"
    else:
        package.json("provider-result.json", {"status_code": response.status_code, "body": response.json()})
        package.json("ledger-snapshot.json", after)
        cost = str(Decimal(str(after["spent_usd"])) - Decimal(str(before["spent_usd"])))
        if response.status_code == 201:
            model_id = response.json()["model"]
            stdout = "\n".join(
                [
                    "OPENAI · CORRIDA REAL",
                    f"Extracción estructurada -> {response.status_code}",
                    f"Modelo devuelto: {model_id}",
                    f"Costo exacto de esta corrida: US${cost}",
                ]
            )
        else:
            model_id = "gpt-6-luna"
            stdout = "\n".join(
                [
                    "OPENAI · INTENTO REAL NO APROBADO",
                    f"Estado sanitizado -> {response.status_code}",
                    f"Código -> {response.json().get('code')}",
                    "No se presenta como corrida exitosa.",
                ]
            )
    package.json("http-traces.json", traces)
    package.finish(
        stdout,
        provider=args.provider,
        model_id=model_id,
        cost_usd=cost,
        latency_ns=sum(trace["latency_ns"] for trace in traces),
    )


if __name__ == "__main__":
    main()

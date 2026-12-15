from __future__ import annotations

import argparse
from pathlib import Path

from criba_intake.demos.common import CapturePackage, command_for, test_client, traced_request
from criba_intake.main import app


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--capture-dir", required=True, type=Path)
    args = parser.parse_args()
    package = CapturePackage("api-1-1", args.capture_dir, command_for("api_1_1", args.capture_dir))
    with test_client() as client:
        response, trace = traced_request(client, "GET", "/health", request_id="api-1-1-health")
    routes = sorted(app.openapi()["paths"])
    package.json("health.json", response.json())
    package.json("routes.json", {"routes": routes})
    package.json("http-traces.json", [trace])
    stdout = "\n".join(
        [
            "CRIBA INTAKE · CASO FICTICIO",
            f"GET /health -> {response.status_code}",
            f"Respuesta: {response.json()}",
            f"Rutas registradas: {len(routes)}",
            "Modelo: SIMULACIÓN · MODELO FALSO",
        ]
    )
    package.finish(stdout, latency_ns=trace["latency_ns"])


if __name__ == "__main__":
    main()

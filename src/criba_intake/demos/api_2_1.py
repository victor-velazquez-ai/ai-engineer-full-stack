from __future__ import annotations

import argparse
from pathlib import Path

from criba_intake.demos.common import CapturePackage, command_for, test_client, traced_request


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--capture-dir", required=True, type=Path)
    args = parser.parse_args()
    package = CapturePackage("api-2-1", args.capture_dir, command_for("api_2_1", args.capture_dir))
    traces = []
    with test_client() as client:
        health, trace = traced_request(client, "GET", "/health", request_id="api-2-1-health")
        traces.append(trace)
        docs, trace = traced_request(client, "GET", "/docs", request_id="api-2-1-docs")
        traces.append(trace)
        openapi, trace = traced_request(client, "GET", "/openapi.json", request_id="api-2-1-openapi")
        traces.append(trace)
    package.json("http-traces.json", traces)
    package.json("server.json", {"health": health.status_code, "docs": docs.status_code, "openapi": openapi.status_code})
    stdout = "\n".join(
        [
            "FASTAPI LOCAL · EVIDENCIA REAL",
            f"GET /health -> {health.status_code}",
            f"GET /docs -> {docs.status_code} ({len(docs.content)} bytes)",
            f"GET /openapi.json -> {openapi.status_code}",
            "Clip de navegador: clip-docs.webm (artifact separado).",
        ]
    )
    package.finish(stdout, latency_ns=sum(trace["latency_ns"] for trace in traces))


if __name__ == "__main__":
    main()

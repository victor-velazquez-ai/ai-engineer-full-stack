from __future__ import annotations

import argparse
from pathlib import Path

from criba_intake.core.config import Settings
from criba_intake.demos.common import CapturePackage, command_for, test_client, traced_request


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--capture-dir", required=True, type=Path)
    args = parser.parse_args()
    package = CapturePackage("api-1-2", args.capture_dir, command_for("api_1_2", args.capture_dir))
    pdf_path = Settings.from_env().data_dir / "cv-sintetico-diana-ortiz.pdf"
    traces = []
    with test_client() as client:
        created, trace = traced_request(
            client,
            "POST",
            "/cvs",
            request_id="api-1-2-201",
            auth=("sofia", "sofia1234"),
            data={"vacante_id": "vac-meridian-ops-001"},
            files={"file": (pdf_path.name, pdf_path.read_bytes(), "application/pdf")},
            request_summary={"body": "multipart/form-data", "file": "CV SINTÉTICO", "vacante_id": "vac-meridian-ops-001"},
        )
        traces.append(trace)
        invalid, trace = traced_request(
            client,
            "POST",
            "/cvs",
            request_id="api-1-2-422",
            auth=("sofia", "sofia1234"),
            data={"vacante_id": "INVALID"},
            files={"file": (pdf_path.name, pdf_path.read_bytes(), "application/pdf")},
            request_summary={"body": "multipart/form-data", "vacante_id": "INVALID"},
        )
        traces.append(trace)
        hidden, trace = traced_request(
            client,
            "GET",
            "/cvs/cv-meridian-diana",
            request_id="api-1-2-404",
            auth=("marcus", "marcus1234"),
            request_summary={"identity": "marcus", "tenant": "northstar-health"},
        )
        traces.append(trace)
    package.json("http-traces.json", traces)
    package.json("created-cv.json", created.json())
    stdout = "\n".join(
        [
            "HTTP REAL · CV SINTÉTICO · CASO FICTICIO",
            f"POST /cvs válido -> {created.status_code}",
            f"POST /cvs contrato inválido -> {invalid.status_code}",
            f"GET CV ajeno como marcus -> {hidden.status_code}",
            "Credenciales redactadas en los artifacts.",
        ]
    )
    package.finish(stdout, latency_ns=sum(trace["latency_ns"] for trace in traces))


if __name__ == "__main__":
    main()

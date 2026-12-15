from __future__ import annotations

import argparse
from pathlib import Path

from criba_intake.core.config import Settings
from criba_intake.demos.common import CapturePackage, command_for, test_client, traced_request


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--capture-dir", required=True, type=Path)
    args = parser.parse_args()
    package = CapturePackage("api-2-2", args.capture_dir, command_for("api_2_2", args.capture_dir))
    pdf_path = Settings.from_env().data_dir / "cv-sintetico-diana-ortiz.pdf"
    pdf = pdf_path.read_bytes()
    traces = []
    with test_client() as client:
        valid, trace = traced_request(
            client,
            "POST",
            "/cvs",
            request_id="api-2-2-valid",
            auth=("sofia", "sofia1234"),
            data={"vacante_id": "vac-meridian-ops-001"},
            files={"file": (pdf_path.name, pdf, "application/pdf")},
            request_summary={"case": "valid", "file": "CV SINTÉTICO"},
        )
        traces.append(trace)
        cases = [
            ({"data": {"vacante_id": "INVALID"}, "files": {"file": (pdf_path.name, pdf, "application/pdf")}}, "vacante_id inválido"),
            ({"data": {}, "files": {"file": (pdf_path.name, pdf, "application/pdf")}}, "falta vacante_id"),
            ({"data": {"vacante_id": "vac-meridian-ops-001"}}, "falta file"),
        ]
        invalid_responses = []
        for index, (kwargs, label) in enumerate(cases, start=1):
            response, trace = traced_request(
                client,
                "POST",
                "/cvs",
                request_id=f"api-2-2-invalid-{index}",
                auth=("sofia", "sofia1234"),
                request_summary={"case": label},
                **kwargs,
            )
            traces.append(trace)
            invalid_responses.append((label, response.status_code))
    package.json("validation-traces.json", traces)
    package.json("valid-cv.json", valid.json())
    stdout = "\n".join(
        [
            "PYDANTIC + FASTAPI · VALIDACIÓN REAL",
            f"Caso válido -> {valid.status_code}",
            *[f"{label} -> {status}" for label, status in invalid_responses],
            "Los cuatro resultados provienen de la app ejecutada.",
        ]
    )
    package.finish(stdout, latency_ns=sum(trace["latency_ns"] for trace in traces))


if __name__ == "__main__":
    main()

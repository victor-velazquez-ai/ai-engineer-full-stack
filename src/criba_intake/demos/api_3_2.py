from __future__ import annotations

import argparse
from pathlib import Path

from criba_intake.demos.common import CapturePackage, command_for, test_client, traced_request


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--capture-dir", required=True, type=Path)
    args = parser.parse_args()
    package = CapturePackage("api-3-2", args.capture_dir, command_for("api_3_2", args.capture_dir))
    path = "/cvs/cv-meridian-diana"
    traces = []
    with test_client() as client:
        sofia, trace = traced_request(
            client,
            "GET",
            path,
            request_id="api-3-2-sofia",
            auth=("sofia", "sofia1234"),
            request_summary={"identity": "sofia", "tenant_derived": "meridian-logistics"},
        )
        traces.append(trace)
        marcus, trace = traced_request(
            client,
            "GET",
            path,
            request_id="api-3-2-marcus",
            auth=("marcus", "marcus1234"),
            request_summary={"identity": "marcus", "tenant_derived": "northstar-health"},
        )
        traces.append(trace)
        anonymous, trace = traced_request(
            client,
            "GET",
            path,
            request_id="api-3-2-anonymous",
            request_summary={"identity": "none", "authorization_header": "absent"},
        )
        traces.append(trace)
    package.json("tenant-http-traces.json", traces)
    stdout = "\n".join(
        [
            "AISLAMIENTO MULTIEMPRESA · CASO FICTICIO",
            f"sofia / Meridian / mismo CV -> {sofia.status_code}",
            f"marcus / Northstar / mismo CV -> {marcus.status_code}",
            f"sin credenciales -> {anonymous.status_code}",
            "El body y el query nunca eligen tenant_id.",
        ]
    )
    package.finish(stdout, latency_ns=sum(trace["latency_ns"] for trace in traces))


if __name__ == "__main__":
    main()

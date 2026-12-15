from __future__ import annotations

import argparse
from pathlib import Path

from criba_intake.demos.common import CapturePackage, command_for
from criba_intake.main import app


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--capture-dir", required=True, type=Path)
    args = parser.parse_args()
    package = CapturePackage("api-1-3", args.capture_dir, command_for("api_1_3", args.capture_dir))
    schema = app.openapi()
    paths = {
        path: {
            method: {"operationId": operation.get("operationId"), "responses": sorted(operation.get("responses", {}))}
            for method, operation in methods.items()
        }
        for path, methods in schema["paths"].items()
    }
    package.json("openapi-paths.json", {"openapi": schema["openapi"], "title": schema["info"]["title"], "paths": paths})
    stdout = "\n".join(
        [
            "CONTRATO OPENAPI GENERADO",
            f"Versión OpenAPI: {schema['openapi']}",
            f"Recursos/rutas: {len(paths)}",
            *[f"- {path}: {', '.join(method.upper() for method in methods)}" for path, methods in paths.items()],
        ]
    )
    package.finish(stdout)


if __name__ == "__main__":
    main()

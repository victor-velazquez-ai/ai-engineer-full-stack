from __future__ import annotations

import argparse
import re
import subprocess
from pathlib import Path

from criba_intake.core.config import REPO_ROOT, Settings
from criba_intake.demos.common import CapturePackage, command_for


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--capture-dir", required=True, type=Path)
    args = parser.parse_args()
    package = CapturePackage("api-3-1", args.capture_dir, command_for("api_3_1", args.capture_dir))
    tracked_raw = subprocess.run(["git", "ls-files", "-z"], cwd=REPO_ROOT, check=True, capture_output=True).stdout
    tracked = [Path(value.decode("utf-8")) for value in tracked_raw.split(b"\0") if value]
    findings = []
    for relative in tracked:
        path = REPO_ROOT / relative
        if path.suffix.lower() in {".pdf", ".png", ".webm"}:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        if re.search(r"sk-[A-Za-z0-9]{20,}", text):
            findings.append(str(relative))
    tree = sorted(
        str(path.relative_to(REPO_ROOT)).replace("\\", "/")
        for path in (REPO_ROOT / "src" / "criba_intake").rglob("*.py")
        if "__pycache__" not in path.parts
    )
    package.json("project-tree.json", {"files": tree})
    package.json("config-redacted.json", Settings.from_env().public_view())
    package.json("secret-scan.json", {"tracked_files_scanned": len(tracked), "findings": findings, "secrets_found": len(findings)})
    stdout = "\n".join(
        [
            "ESTRUCTURA Y SECRETOS",
            f"Archivos Python de la app: {len(tree)}",
            f"Archivos versionados escaneados: {len(tracked)}",
            f"Secretos encontrados: {len(findings)}",
            "Configuración visible: modo fake; secreto [REDACTADO]",
            "Proveedor compartido: Depends(..., scope=\"lifespan\")",
        ]
    )
    package.finish(stdout)


if __name__ == "__main__":
    main()

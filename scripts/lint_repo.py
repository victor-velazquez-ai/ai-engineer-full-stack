"""Lint ligero y reproducible del repo, sin herramientas nuevas."""

from __future__ import annotations

import ast
import re
import subprocess
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]
ACTION_PIN = re.compile(r"uses:\s*[\w.-]+/[\w.-]+@([0-9a-f]{40})\s+#\s+v\d")


def tracked_files() -> list[Path]:
    result = subprocess.run(
        ["git", "ls-files", "-z"], cwd=ROOT, check=True, capture_output=True
    )
    return [ROOT / raw.decode("utf-8") for raw in result.stdout.split(b"\0") if raw]


def main() -> int:
    failures: list[str] = []
    for path in tracked_files():
        if path.suffix == ".py":
            try:
                ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            except (SyntaxError, UnicodeError) as exc:
                failures.append(f"Python inválido: {path.relative_to(ROOT)}: {exc}")

    workflows = sorted((ROOT / ".github" / "workflows").glob("*.yml"))
    if not workflows:
        failures.append("No hay workflows para revisar")
    for path in workflows:
        source = path.read_text(encoding="utf-8")
        try:
            yaml.safe_load(source)
        except yaml.YAMLError as exc:
            failures.append(f"YAML inválido: {path.relative_to(ROOT)}: {exc}")
        if "pull_request_target" in source:
            failures.append(f"Trigger prohibido: {path.relative_to(ROOT)}")
        for line_number, line in enumerate(source.splitlines(), start=1):
            if "uses:" in line and not ACTION_PIN.search(line):
                failures.append(
                    f"Acción sin SHA completo y versión: {path.relative_to(ROOT)}:{line_number}"
                )

    if failures:
        print("\n".join(f"[lint] {failure}" for failure in failures))
        return 1
    print(f"[ok] lint: {sum(path.suffix == '.py' for path in tracked_files())} archivos Python y {len(workflows)} workflow(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Prepara el conflicto didáctico de FS4 en el repositorio actual."""

from __future__ import annotations

import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "src" / "criba_intake" / "review_checks.py"
ANCHOR = '    "tests-green",\n'


def git(*arguments: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *arguments],
        cwd=ROOT,
        check=check,
        text=True,
        encoding="utf-8",
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )


def add_rule(rule: str) -> None:
    source = TARGET.read_text(encoding="utf-8")
    if source.count(ANCHOR) != 1:
        raise SystemExit("La base del reto no coincide con el checkpoint fs4-final.")
    TARGET.write_text(source.replace(ANCHOR, ANCHOR + f'    "{rule}",\n'), encoding="utf-8")


def main() -> None:
    if git("status", "--porcelain", check=True).stdout.strip():
        raise SystemExit("El working tree debe estar limpio antes de preparar el reto.")

    base_branch = git("branch", "--show-current").stdout.strip()
    if not base_branch:
        raise SystemExit("Ejecuta el preparador desde una rama, no con HEAD separado.")
    base = git("rev-parse", "HEAD").stdout.strip()

    git("switch", "-c", "reto/fs4-tenant", base)
    add_rule("tenant-isolation")
    git("add", str(TARGET.relative_to(ROOT)))
    git("commit", "-m", "feat(reto): exige aislamiento por tenant")

    git("switch", "-c", "reto/fs4-secrets", base)
    add_rule("no-secrets")
    git("add", str(TARGET.relative_to(ROOT)))
    git("commit", "-m", "feat(reto): exige revisión de secretos")

    merged = git("merge", "--no-ff", "reto/fs4-tenant", check=False)
    if merged.returncode == 0:
        raise SystemExit("Se esperaba un conflicto didáctico, pero el merge terminó limpio.")

    print("Reto FS4 preparado: Git dejó un conflicto intencional.")
    print("Conserva tenant-isolation y no-secrets, completa docs/reto-fs4-pr.md y confirma.")
    print(f"Rama de trabajo: reto/fs4-secrets · base original: {base_branch}")


if __name__ == "__main__":
    main()

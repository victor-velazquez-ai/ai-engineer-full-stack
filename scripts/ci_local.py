"""Ruta B local de FS7. Toda evidencia remota se rotula como simulación."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
LOCAL_IMAGE = "criba-api:fs7-local"
DIGEST = re.compile(r"^sha256:[0-9a-f]{64}$")


def run(command: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        cwd=ROOT,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


def quality() -> int:
    print("SIMULACIÓN: no es un run de GitHub Actions.")
    print("DAG declarado: quality -> tests + eval -> build")
    return run([sys.executable, "scripts/lint_repo.py"]).returncode


def docker_ready() -> bool:
    if shutil.which("docker") is None:
        print("Docker no está disponible; no se construyó imagen ni se generó digest.", file=sys.stderr)
        return False
    completed = subprocess.run(
        ["docker", "info"], cwd=ROOT, capture_output=True, text=True, check=False
    )
    if completed.returncode:
        print("Docker no responde; no se construyó imagen ni se generó digest.", file=sys.stderr)
        return False
    return True


def delivery(no_push: bool) -> int:
    if not no_push:
        print("La ruta B exige --no-push.", file=sys.stderr)
        return 2
    print("SIMULACIÓN: ambiente production-course-demo y aprobación del revisor.")
    print("SIMULACIÓN: GHCR no será contactado; no hay push.")
    if not docker_ready():
        return 2
    built = run(["docker", "build", "--tag", LOCAL_IMAGE, "."])
    if built.returncode:
        print("La construcción local falló; no se informa ningún digest.", file=sys.stderr)
        return built.returncode
    inspected = subprocess.run(
        ["docker", "image", "inspect", LOCAL_IMAGE, "--format", "{{json .Id}}"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if inspected.returncode:
        print("No se pudo leer el ID local; no se informa ningún digest.", file=sys.stderr)
        return inspected.returncode
    try:
        image_id = json.loads(inspected.stdout.strip())
    except json.JSONDecodeError:
        print("Docker devolvió un ID no válido; no se informa ningún digest.", file=sys.stderr)
        return 2
    if not isinstance(image_id, str) or not DIGEST.fullmatch(image_id):
        print("Docker no devolvió un digest local válido.", file=sys.stderr)
        return 2
    print(f"DIGEST LOCAL REAL: {image_id}")
    print("SIMULACIÓN: publicaría ese contenido sólo después de una autorización externa.")
    return 0


def rollback(digest: str) -> int:
    if not DIGEST.fullmatch(digest):
        print("Digest inválido: usa sha256: seguido por 64 hexadecimales minúsculos.", file=sys.stderr)
        return 2
    print("SIMULACIÓN: aprobación del ambiente production-course-demo.")
    print(f"SIMULACIÓN: promovería el digest proporcionado {digest} sin reconstruir.")
    print("SIMULACIÓN: no se contactó GitHub, GHCR ni un ambiente real.")
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("quality")
    delivery_parser = subparsers.add_parser("delivery")
    delivery_parser.add_argument("--no-push", action="store_true", required=True)
    rollback_parser = subparsers.add_parser("rollback")
    rollback_parser.add_argument("--digest", required=True)
    return parser.parse_args()


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    args = parse_args()
    if args.command == "quality":
        return quality()
    if args.command == "delivery":
        return delivery(args.no_push)
    return rollback(args.digest)


if __name__ == "__main__":
    raise SystemExit(main())

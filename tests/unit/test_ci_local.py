from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def invoke(*arguments: str, path: str | None = None) -> subprocess.CompletedProcess[str]:
    environment = dict(os.environ)
    if path is not None:
        environment["PATH"] = path
    return subprocess.run(
        [sys.executable, "scripts/ci_local.py", *arguments],
        cwd=ROOT,
        env=environment,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )


def test_quality_local_esta_rotulada() -> None:
    completed = invoke("quality")
    assert completed.returncode == 0
    assert "SIMULACIÓN" in completed.stdout
    assert "quality -> tests + eval -> build" in completed.stdout


def test_delivery_sin_docker_no_inventa_digest(tmp_path: Path) -> None:
    completed = invoke("delivery", "--no-push", path=str(tmp_path))
    assert completed.returncode != 0
    combined = completed.stdout + completed.stderr
    assert "Docker no está disponible" in combined
    assert "DIGEST LOCAL REAL" not in combined
    assert "sha256:" not in combined


def test_rollback_solo_simula_el_digest_recibido() -> None:
    digest = "sha256:" + "a" * 64
    completed = invoke("rollback", "--digest", digest)
    assert completed.returncode == 0
    assert "SIMULACIÓN" in completed.stdout
    assert digest in completed.stdout
    assert "no se contactó GitHub" in completed.stdout


def test_rollback_rechaza_digest_invalido() -> None:
    completed = invoke("rollback", "--digest", "sha256:abc")
    assert completed.returncode == 2
    assert "Digest inválido" in completed.stderr

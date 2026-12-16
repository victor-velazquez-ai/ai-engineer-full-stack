from __future__ import annotations

import re
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[2]
SHA_ACTION = re.compile(r"uses:\s*[\w.-]+/[\w.-]+@[0-9a-f]{40}\s+#\s+v\d")


def load_jobs(name: str) -> dict[str, object]:
    document = yaml.safe_load((ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8"))
    return document["jobs"]


def test_ci_fija_acciones_permisos_y_dependencias() -> None:
    path = ROOT / ".github" / "workflows" / "ci.yml"
    source = path.read_text(encoding="utf-8")
    action_lines = [line for line in source.splitlines() if "uses:" in line]
    assert action_lines and all(SHA_ACTION.search(line) for line in action_lines)
    assert "pull_request_target" not in source
    jobs = load_jobs("ci.yml")
    assert set(jobs) == {"quality", "tests", "eval", "build"}
    assert jobs["tests"]["needs"] == "quality"
    assert jobs["eval"]["needs"] == "quality"
    assert set(jobs["build"]["needs"]) == {"tests", "eval"}
    assert all(job["permissions"] == {"contents": "read"} for job in jobs.values())


def test_cache_de_ci_solo_guarda_dependencias() -> None:
    source = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "path: ~/.cache/uv" in source
    assert "node_modules" not in source
    assert "path: reports/" not in source


def test_delivery_publica_digest_y_serializa_ambiente() -> None:
    path = ROOT / ".github" / "workflows" / "delivery.yml"
    source = path.read_text(encoding="utf-8")
    action_lines = [line for line in source.splitlines() if "uses:" in line]
    assert action_lines and all(SHA_ACTION.search(line) for line in action_lines)
    jobs = load_jobs("delivery.yml")
    assert jobs["publish"]["needs"] == "build"
    assert jobs["build"]["needs"] == ["tests", "eval"]
    assert jobs["deploy"]["needs"] == "resolve-digest"
    # Un dispatch (promover o revertir) salta publish: deploy debe correr igual si resolve-digest pasó.
    assert "!cancelled()" in jobs["deploy"]["if"]
    assert "needs.resolve-digest.result == 'success'" in jobs["deploy"]["if"]
    assert jobs["deploy"]["environment"] == "production-course-demo"
    assert jobs["deploy"]["concurrency"]["group"] == "production-course-demo"
    assert jobs["quality"]["permissions"] == {"contents": "read"}
    assert jobs["publish"]["permissions"] == {"contents": "read", "packages": "write"}
    assert "steps.publish.outputs.digest" in source
    assert "@sha256:" not in source
    assert "pull_request_target" not in source


def test_capturador_fs7_es_bom_vigilado_y_local_por_defecto() -> None:
    path = ROOT / "scripts" / "fs7-capture.ps1"
    raw = path.read_bytes()
    source = raw.decode("utf-8-sig")
    assert raw.startswith(b"\xef\xbb\xbf")
    assert '[string]$Route = "B"' in source
    assert "La ruta A necesita la aprobación del dueño" in source
    assert "[IO.Path]::IsPathRooted($Out)" in source
    assert "$initialRam -ge 84.0" in source
    assert "$ram -ge 86.0" in source
    assert "C:\\curso-ci\\_pytest-capturas" in source
    assert "finally" in source

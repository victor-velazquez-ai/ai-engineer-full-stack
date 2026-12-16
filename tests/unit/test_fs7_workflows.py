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

import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml


pytestmark = [pytest.mark.challenge, pytest.mark.fs7_challenge]
ROOT = Path(__file__).resolve().parents[2]


def test_build_exige_eval_como_dependencia(tmp_path: Path) -> None:
    workflow = yaml.safe_load(
        (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    )
    jobs = workflow["jobs"]
    assert "eval" in jobs, "Agrega el job eval al workflow"
    needs = jobs["build"]["needs"]
    assert "eval" in needs, "Agrega eval a needs del job build"
    eval_commands = "\n".join(
        step.get("run", "") for step in jobs["eval"]["steps"] if isinstance(step, dict)
    )
    assert "--min-field 0.95 --min-overall 0.98" in eval_commands

    gold = json.loads((ROOT / "data" / "fs7" / "gold.json").read_text(encoding="utf-8"))
    assert len(gold["cases"]) == 20

    green = subprocess.run(
        [
            sys.executable,
            "scripts/eval_fs7.py",
            "--gold", "data/fs7/gold.json",
            "--prompt", "prompts/extract-profile.txt",
            "--min-field", "0.95",
            "--min-overall", "0.98",
            "--out", str(tmp_path / "verde.json"),
        ],
        cwd=ROOT,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    assert green.returncode == 0
    green_report = json.loads((tmp_path / "verde.json").read_text(encoding="utf-8"))
    assert green_report["cases"] == 20
    assert len(green_report["results"]) == 20

    red = subprocess.run(
        [
            sys.executable,
            "scripts/eval_fs7.py",
            "--gold", "data/fs7/gold.json",
            "--prompt", "prompts/regresivo.txt",
            "--min-field", "0.95",
            "--min-overall", "0.98",
            "--out", str(tmp_path / "regresivo.json"),
        ],
        cwd=ROOT,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    assert red.returncode == 1
    assert "campos bajo umbral" in red.stdout
    assert "full_name" in red.stdout and "skills" in red.stdout

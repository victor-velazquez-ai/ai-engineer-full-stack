from __future__ import annotations

import json
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from scripts.eval_fs7 import evaluate


pytestmark = pytest.mark.eval
ROOT = Path(__file__).resolve().parents[2]
GOLD = ROOT / "data" / "fs7" / "gold.json"


def test_dataset_fs7_tiene_veinte_casos_sinteticos_balanceados() -> None:
    gold = json.loads(GOLD.read_text(encoding="utf-8"))
    cases = gold["cases"]
    assert len(cases) == 20
    assert len(gold["fields"]) == 7
    assert {case["tenant"] for case in cases} == {
        "Meridian Logistics",
        "Northstar Health",
    }
    assert {case["category"] for case in cases} == {"normal", "edge"}
    assert sum(case["category"] == "normal" for case in cases) == 10
    assert all(case["profile"]["email"].endswith("@example.com") for case in cases)
    assert all("CV SINTÉTICO" in (GOLD.parent / case["filename"]).read_text(encoding="utf-8") for case in cases)


def test_eval_completa_es_offline_y_perfecta(monkeypatch: pytest.MonkeyPatch) -> None:
    def no_network(*args: object, **kwargs: object) -> None:
        del args, kwargs
        raise AssertionError("la eval intentó abrir un socket")

    monkeypatch.setattr(socket, "socket", no_network)
    report = evaluate(GOLD, ROOT / "prompts" / "extract-profile.txt")
    assert report["cases"] == 20
    assert report["comparisons"] == 140
    assert report["overall"] == 1.0
    assert set(report["field_scores"].values()) == {1.0}


def test_prompt_regresivo_devuelve_uno_y_nombra_campos(tmp_path: Path) -> None:
    output = tmp_path / "regresivo.json"
    completed = subprocess.run(
        [
            sys.executable,
            "scripts/eval_fs7.py",
            "--gold",
            "data/fs7/gold.json",
            "--prompt",
            "prompts/regresivo.txt",
            "--min-field",
            "0.95",
            "--min-overall",
            "0.98",
            "--out",
            str(output),
        ],
        cwd=ROOT,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    assert completed.returncode == 1
    assert "campos bajo umbral" in completed.stdout
    assert "full_name" in completed.stdout
    assert "skills" in completed.stdout
    report = json.loads(output.read_text(encoding="utf-8"))
    assert report["cases"] == 20
    assert report["passed"] is False


def test_umbrales_fs7_estan_congelados_en_workflow() -> None:
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "--min-field 0.95 --min-overall 0.98" in workflow

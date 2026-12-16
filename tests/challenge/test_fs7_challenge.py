from pathlib import Path

import pytest
import yaml


pytestmark = [pytest.mark.challenge, pytest.mark.fs7_challenge]
ROOT = Path(__file__).resolve().parents[2]


def test_build_exige_eval_como_dependencia() -> None:
    workflow = yaml.safe_load(
        (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    )
    needs = workflow["jobs"]["build"]["needs"]
    assert "eval" in needs, "Agrega eval a needs del job build"

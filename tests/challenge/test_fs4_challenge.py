from __future__ import annotations

import re
from pathlib import Path

import pytest

from criba_intake.review_checks import REQUIRED_REVIEW_CHECKS, review_ready


pytestmark = [pytest.mark.challenge, pytest.mark.fs4_challenge]
ROOT = Path(__file__).resolve().parents[2]


def test_review_keeps_both_sides_of_the_conflict() -> None:
    required = set(REQUIRED_REVIEW_CHECKS)

    assert {"tenant-isolation", "no-secrets"}.issubset(required)
    assert review_ready(required)
    assert not review_ready(required - {"tenant-isolation"})
    assert not review_ready(required - {"no-secrets"})


def test_pr_description_is_complete() -> None:
    description = (ROOT / "docs" / "reto-fs4-pr.md").read_text(encoding="utf-8")

    assert not re.search(r"^(<<<<<<<|=======|>>>>>>>)", description, re.MULTILINE)
    assert "<!--" not in description
    assert all(
        heading in description
        for heading in ("## Resumen", "## Riesgo y alcance", "## Pruebas y evidencia", "## Checklist")
    )
    assert len(re.sub(r"(?m)^#.*$|\s+|- \[[ xX]\]", "", description)) >= 120
    boxes = re.findall(r"(?m)^- \[([ xX])\]", description)
    assert len(boxes) >= 4
    assert all(box.lower() == "x" for box in boxes)
    assert "python scripts/check.py --solo-reto" in description

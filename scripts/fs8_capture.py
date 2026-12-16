"""Produce la salida textual de cada escenario de captura de FS8."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # permite correrlo como archivo
from scripts.generate_fs8_raw import build_records, generate  # noqa: E402
from criba_intake.data_pipeline.layers import run_pipeline  # noqa: E402


REPO = Path(__file__).resolve().parents[1]


def _print(document: object) -> None:
    print(json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True))


def _sources() -> dict[str, object]:
    return {
        "label": "DATOS SINTÉTICOS · CASO FICTICIO",
        "sources": [
            "PDF, manifiesto y oro sintéticos de FS1/FS5",
            "extracciones y feedback sintéticos de FS2",
            "respuestas falsas y grabadas de FS10",
        ],
        "records": 24,
        "companies": ["Meridian Logistics", "Northstar Health"],
        "network": False,
    }


def _incremental(root: Path) -> dict[str, object]:
    raw = generate(root / "raw")
    first = run_pipeline(raw, root)
    second = run_pipeline(raw, root)
    record = dict(build_records()[0])
    record.update(
        record_id="fs8-capture-new",
        extraction_id="ext-fs8-capture-new",
        candidate_id="cand-fs8-capture-new",
        email="captura@example.com",
        corrected_at="2026-12-16T19:00:00+00:00",
    )
    extra = root / "raw" / "batch-c.jsonl"
    extra.write_text(
        json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    third = run_pipeline([*raw, extra], root)
    return {"first": first, "second": second, "new_batch": third}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--scenario",
        required=True,
        choices=("inventory", "bronze", "silver", "gold", "incremental", "orchestrate", "challenge"),
    )
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()

    if args.scenario == "inventory":
        _print(_sources())
        return
    if args.scenario == "challenge":
        completed = subprocess.run(
            [sys.executable, "scripts/check.py", "--solo-reto"],
            cwd=REPO,
            check=False,
        )
        raise SystemExit(completed.returncode)
    if args.scenario == "incremental":
        _print(_incremental(args.root))
        return

    raw = generate(args.root / "raw")
    report = run_pipeline(raw, args.root)
    if args.scenario == "bronze":
        _print({"new_files": report["new_files"], "bronze": report["counts"]["bronze"], "hashes": report["hashes"]})
    elif args.scenario == "silver":
        _print({"counts": report["counts"], "rule_ids": ["required_fields", "email_valid", "corrected_at_valid", "years_experience_valid"]})
    elif args.scenario == "gold":
        _print({"gold_metrics": report["counts"]["gold_metrics"], "gold_training": report["counts"]["gold_training"], "hashes": report["hashes"]})
    else:
        _print(report)


if __name__ == "__main__":
    main()

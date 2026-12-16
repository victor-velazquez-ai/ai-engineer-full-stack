"""Eval FS7 offline sobre CVs sintéticos y un proveedor falso."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Callable

from criba_intake.providers.fake import FS7_PROFILE_FIELDS, PromptAwareFakeProvider


ROOT = Path(__file__).resolve().parents[1]
E164 = re.compile(r"^\+[1-9]\d{7,14}$")


def normalize_text(value: object) -> str:
    return str(value).strip().casefold()


def normalize_phone(value: object) -> str:
    phone = re.sub(r"[^\d+]", "", str(value).strip())
    if not E164.fullmatch(phone):
        return f"inválido:{phone}"
    return phone


def normalize_years(value: object) -> int | str:
    try:
        return int(value)
    except (TypeError, ValueError):
        return f"inválido:{value}"


def normalize_skills(value: object) -> frozenset[str]:
    if not isinstance(value, list):
        return frozenset({f"inválido:{value}"})
    return frozenset(normalize_text(item) for item in value)


NORMALIZERS: dict[str, Callable[[object], object]] = {
    "full_name": normalize_text,
    "email": normalize_text,
    "phone": normalize_phone,
    "location": normalize_text,
    "current_title": normalize_text,
    "years_experience": normalize_years,
    "skills": normalize_skills,
}


def evaluate(gold_path: Path, prompt_path: Path) -> dict[str, object]:
    gold = json.loads(gold_path.read_text(encoding="utf-8"))
    cases = gold["cases"]
    if len(cases) != 20:
        raise ValueError(f"FS7 exige exactamente 20 casos; hay {len(cases)}")
    if tuple(gold["fields"]) != FS7_PROFILE_FIELDS:
        raise ValueError("El esquema oro no contiene los siete campos versionados")

    provider = PromptAwareFakeProvider(prompt_path.read_text(encoding="utf-8"))
    correct = {field: 0 for field in FS7_PROFILE_FIELDS}
    results: list[dict[str, object]] = []
    for case in cases:
        cv_path = gold_path.parent / case["filename"]
        cv = cv_path.read_bytes()
        actual_sha = __import__("hashlib").sha256(cv).hexdigest()
        if actual_sha != case["sha256"]:
            raise ValueError(f"SHA distinto para {case['id']}: {actual_sha}")
        predicted = provider.extract_profile(cv, case["profile"])
        case_fields: dict[str, bool] = {}
        for field in FS7_PROFILE_FIELDS:
            matched = NORMALIZERS[field](predicted.get(field)) == NORMALIZERS[field](
                case["profile"][field]
            )
            case_fields[field] = matched
            correct[field] += int(matched)
        results.append({"id": case["id"], "fields": case_fields})

    total = len(cases) * len(FS7_PROFILE_FIELDS)
    scores = {field: correct[field] / len(cases) for field in FS7_PROFILE_FIELDS}
    overall = sum(correct.values()) / total
    return {
        "schema_version": "fs7.eval-report.v1",
        "simulation": True,
        "provider": provider.model_id,
        "cases": len(cases),
        "comparisons": total,
        "missing_prompt_fields": list(provider.missing_fields),
        "field_scores": scores,
        "overall": overall,
        "results": results,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gold", type=Path, required=True)
    parser.add_argument("--prompt", type=Path, required=True)
    parser.add_argument("--min-field", type=float, default=0.95)
    parser.add_argument("--min-overall", type=float, default=0.98)
    parser.add_argument("--out", type=Path, required=True)
    return parser.parse_args()


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    args = parse_args()
    if not 0 <= args.min_field <= 1 or not 0 <= args.min_overall <= 1:
        raise SystemExit("Los umbrales deben estar entre 0 y 1")
    report = evaluate(args.gold, args.prompt)
    scores = report["field_scores"]
    failed_fields = [field for field, score in scores.items() if score < args.min_field]
    passed = not failed_fields and report["overall"] >= args.min_overall
    report["thresholds"] = {
        "min_field": args.min_field,
        "min_overall": args.min_overall,
    }
    report["failed_fields"] = failed_fields
    report["passed"] = passed
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print("SIMULACIÓN: proveedor falso offline; no predice la conducta de un modelo real.")
    print(f"casos={report['cases']} comparaciones={report['comparisons']}")
    for field, score in scores.items():
        print(f"{field}: {score:.2f}")
    print(f"global: {report['overall']:.4f}")
    if failed_fields:
        print("campos bajo umbral: " + ", ".join(failed_fields))
    print("EVAL: VERDE" if passed else "EVAL: ROJA")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())

"""Genera los 24 registros crudos, sintéticos y deterministas de FS8."""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path


SEED = 808
FIRST_NAMES = (
    "Diana", "Maya", "Omar", "Ana", "Bruno", "Camila", "Diego", "Elena",
    "Fabian", "Gabriela", "Hugo", "Ines", "Javier", "Karla", "Leo", "Mara",
    "Nora", "Pablo", "Rita", "Saul", "Tania", "Uriel",
)
LAST_NAMES = (
    "Ortiz", "Chen", "Haddad", "Torres", "Salas", "Neri", "Ibarra", "Cruz",
    "Vega", "Rojas", "Mendez", "Campos", "Soto", "Vela", "Paz", "Kim",
    "Reyes", "Mora", "Leon", "Avila", "Duarte", "Navarro",
)
SKILLS = ("Python", "SQL", "FastAPI", "Docker", "Redis", "Evals")
SOURCE_REFS = (
    "data/fs1/gold.json",
    "data/fs1/cv-sintetico-diana-ortiz.pdf",
    "src/criba_intake/persistence/seeds.py#extractions-feedback",
    "scripts/generate_fs5_batch.py",
    "data/fs10/model-responses/extraction-diana.json",
)


def build_records(seed: int = SEED) -> list[dict[str, object]]:
    rng = random.Random(seed)
    records: list[dict[str, object]] = []
    for index in range(22):
        tenant = "meridian-logistics" if index < 11 else "northstar-health"
        company = "Meridian Logistics" if index < 11 else "Northstar Health"
        first = FIRST_NAMES[index]
        last = LAST_NAMES[index]
        email = f"{first.lower()}.{last.lower()}@example.com"
        corrected_at = f"2026-12-{(index % 9) + 1:02d}T12:00:00+00:00"
        corrected_profile = (
            f"Perfil corregido sintético: {rng.choice(SKILLS)}, "
            f"{rng.choice(SKILLS)} y comunicación clara."
        )
        record: dict[str, object] = {
            "record_id": f"fs8-{index + 1:02d}",
            "tenant_id": tenant,
            "company_name": company,
            "extraction_id": f"ext-fs8-{index + 1:02d}",
            "candidate_id": f"cand-fs8-{index + 1:02d}",
            "full_name": f"{first} {last}",
            "email": email,
            "phone": f"+52550000{index + 101:04d}",
            "raw_years_experience": str((index * 3) % 12),
            "corrected_at": corrected_at,
            "cv_redacted": f"CV sintético redactado {index + 1:02d}: experiencia y habilidades.",
            "corrected_profile": corrected_profile,
            "source_kind": ("cv", "extraction", "feedback", "recorded_response")[index % 4],
            "source_ref": SOURCE_REFS[index % len(SOURCE_REFS)],
            "source_version": "fs8.synthetic.v1",
            "synthetic_label": "DATOS SINTÉTICOS · CASO FICTICIO",
        }
        records.append(record)

    records[18]["email"] = "correo-invalido"
    records[19]["email"] = "sin-dominio@"
    records[20]["corrected_profile"] = ""
    records[21]["corrected_at"] = "fecha-invalida"

    for source_index, suffix in ((0, "a"), (10, "b")):
        duplicate = dict(records[source_index])
        duplicate["record_id"] = f"fs8-dup-{suffix}"
        duplicate["corrected_at"] = "2026-12-15T12:00:00+00:00"
        duplicate["corrected_profile"] = (
            str(duplicate["corrected_profile"]) + " Revisión más reciente."
        )
        records.append(duplicate)
    return records


def generate(destination: Path, seed: int = SEED) -> list[Path]:
    destination.mkdir(parents=True, exist_ok=True)
    records = build_records(seed)
    paths: list[Path] = []
    for batch, chunk in (("batch-a", records[:12]), ("batch-b", records[12:])):
        path = destination / f"{batch}.jsonl"
        text = "".join(
            json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n"
            for record in chunk
        )
        path.write_text(text, encoding="utf-8", newline="\n")
        paths.append(path)
    return paths


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=Path("data/fs8/raw"))
    parser.add_argument("--seed", type=int, default=SEED)
    args = parser.parse_args()
    paths = generate(args.out, args.seed)
    print(json.dumps({"label": "DATOS SINTÉTICOS · CASO FICTICIO", "seed": args.seed, "records": 24, "files": [str(path) for path in paths]}, ensure_ascii=False))


if __name__ == "__main__":
    main()

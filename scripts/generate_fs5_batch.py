"""Genera 500 CVs PDF sintéticos, rotulados y reproducibles para FS5."""

from __future__ import annotations

import argparse
import hashlib
import json
import random
from pathlib import Path


FIRST_NAMES = ["Diana", "Alicia", "Bruno", "Camila", "Diego", "Elena", "Fabian", "Gabriela"]
LAST_NAMES = ["Ortiz", "Navarro", "Ibarra", "Santos", "Vega", "Rojas", "Mendez", "Campos"]
SKILLS = ["Python", "SQL", "FastAPI", "Redis", "Docker", "Pydantic"]


def _pdf(text: str) -> bytes:
    safe = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 12 Tf 50 760 Td ({safe}) Tj ET".encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    output = bytearray(b"%PDF-1.4\n% CV SINTETICO - CASO FICTICIO\n")
    offsets = [0]
    for number, obj in enumerate(objects, 1):
        offsets.append(len(output))
        output.extend(f"{number} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = len(output)
    output.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    for offset in offsets[1:]:
        output.extend(f"{offset:010d} 00000 n \n".encode())
    output.extend(f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return bytes(output)


def generate(destination: Path, seed: int, count: int) -> dict[str, object]:
    rng = random.Random(seed)
    destination.mkdir(parents=True, exist_ok=True)
    documents = []
    for index in range(1, count + 1):
        full_name = "Diana Ortiz" if index == 1 else f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)} {index:03d}"
        email = f"candidate-{index:03d}@example.com"
        skills = rng.sample(SKILLS, k=3)
        label = "CV SINTÉTICO · CASO FICTICIO"
        filename = f"cv-{index:03d}.pdf"
        payload = _pdf(f"{label} | {full_name} | {email} | {', '.join(skills)}")
        (destination / filename).write_bytes(payload)
        documents.append(
            {
                "cv_id": f"cv-fs5-{index:03d}",
                "filename": filename,
                "full_name": full_name,
                "email": email,
                "skills": skills,
                "label": label,
                "sha256": hashlib.sha256(payload).hexdigest(),
            }
        )
    manifest = {"label": "CVs SINTÉTICOS · CASO FICTICIO", "seed": seed, "count": count, "documents": documents}
    (destination / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=int, default=505)
    parser.add_argument("--count", type=int, default=500)
    parser.add_argument("--out", type=Path, default=Path("data/fs5/batch"))
    args = parser.parse_args()
    manifest = generate(args.out, args.seed, args.count)
    print(json.dumps({"label": manifest["label"], "seed": args.seed, "count": args.count, "manifest": str(args.out / "manifest.json")}, ensure_ascii=False))


if __name__ == "__main__":
    main()


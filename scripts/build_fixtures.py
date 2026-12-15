"""Genera los PDF mínimos y el oro de FS1 a partir de datos ficticios."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data" / "fs1"

FIXTURES = [
    {
        "cv_id": "cv-meridian-diana",
        "tenant_id": "meridian-logistics",
        "vacante_id": "vac-meridian-ops-001",
        "filename": "cv-sintetico-diana-ortiz.pdf",
        "profile": {
            "full_name": "Diana Ortiz",
            "email": "diana.ortiz@example.com",
            "phone": "+1-202-555-0101",
            "location": "Austin, TX",
            "current_title": "Operations Analyst",
            "years_experience": 5,
            "skills": ["Python", "SQL", "FastAPI"],
        },
    },
    {
        "cv_id": "cv-meridian-maya",
        "tenant_id": "meridian-logistics",
        "vacante_id": "vac-meridian-ops-001",
        "filename": "cv-sintetico-maya-chen.pdf",
        "profile": {
            "full_name": "Maya Chen",
            "email": "maya.chen@example.com",
            "phone": "+1-202-555-0102",
            "location": "Dallas, TX",
            "current_title": "Backend Engineer",
            "years_experience": 4,
            "skills": ["Python", "FastAPI", "PostgreSQL"],
        },
    },
    {
        "cv_id": "cv-northstar-omar",
        "tenant_id": "northstar-health",
        "vacante_id": "vac-northstar-data-001",
        "filename": "cv-sintetico-omar-haddad.pdf",
        "profile": {
            "full_name": "Omar Haddad",
            "email": "omar.haddad@example.com",
            "phone": "+1-202-555-0103",
            "location": "Boston, MA",
            "current_title": "Clinical Data Engineer",
            "years_experience": 6,
            "skills": ["Python", "SQL", "HL7"],
        },
    },
]


def _pdf_bytes(lines: list[str]) -> bytes:
    escaped = [line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") for line in lines]
    text = ["BT", "/F1 12 Tf", "72 720 Td", "16 TL"]
    for index, line in enumerate(escaped):
        if index:
            text.append("T*")
        text.append(f"({line}) Tj")
    text.append("ET")
    stream = "\n".join(text).encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length " + str(len(stream)).encode("ascii") + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    document = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for number, obj in enumerate(objects, start=1):
        offsets.append(len(document))
        document.extend(f"{number} 0 obj\n".encode("ascii"))
        document.extend(obj)
        document.extend(b"\nendobj\n")
    xref = len(document)
    document.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    document.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        document.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    document.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode("ascii")
    )
    return bytes(document)


def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    documents: dict[str, dict[str, object]] = {}
    for item in FIXTURES:
        profile = item["profile"]
        assert isinstance(profile, dict)
        lines = [
            "CV SINTÉTICO - CASO FICTICIO CRIBA INTAKE",
            f"Nombre: {profile['full_name']}",
            f"Correo: {profile['email']}",
            f"Teléfono: {profile['phone']}",
            f"Ubicación: {profile['location']}",
            f"Puesto actual: {profile['current_title']}",
            f"Experiencia: {profile['years_experience']} años",
            f"Habilidades: {', '.join(profile['skills'])}",
            "Este documento y todos sus datos son inventados.",
        ]
        pdf = _pdf_bytes(lines)
        path = DATA_DIR / str(item["filename"])
        path.write_bytes(pdf)
        sha256 = hashlib.sha256(pdf).hexdigest()
        documents[sha256] = item
    payload = {
        "schema_version": 1,
        "label": "CV SINTÉTICO · todos los datos son ficticios",
        "documents": documents,
    }
    (DATA_DIR / "gold.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()

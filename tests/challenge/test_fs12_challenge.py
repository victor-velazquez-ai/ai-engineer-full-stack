"""Reto FS12: el documento de diseño del caso 3 pasa el verificador.

Caso 3, Redactor de vacantes de Criba Intake: caso ficticio. Sólo Markdown y
biblioteca estándar; sin red, Docker ni servicios.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from scripts.check import (
    FS12_LEDGER_PRICE_URLS,
    fs12_errors,
    fs12_examples,
    fs12_money,
    fs12_sections,
    fs12_table,
)


pytestmark = [pytest.mark.challenge, pytest.mark.fs12_challenge]

ROOT = Path(__file__).resolve().parents[2]
RETO = ROOT / "docs" / "diseno" / "reto.md"


@pytest.fixture
def reto() -> str:
    assert RETO.is_file(), "falta docs/diseno/reto.md"
    return RETO.read_text(encoding="utf-8")


def _rows(text: str, title: str) -> list[list[str]]:
    _, sections = fs12_sections(text)
    table = fs12_table(sections.get(title, []))
    assert table is not None, f"falta la tabla de ## {title}"
    return table[1]


def test_reto_pasa_el_verificador(reto: str) -> None:
    examples, missing = fs12_examples(ROOT)
    assert missing == []
    assert fs12_errors(reto, examples) == {}


def test_reto_es_caso_ficticio_y_usa_conceptos_de_s00(reto: str) -> None:
    text = reto.lower()
    assert "caso ficticio" in text
    for concept in ("streaming", "tiempo al primer token", "velocidad por token", "límite de tasa"):
        assert concept in text, concept


def test_reto_pide_revision_humana_y_aislamiento(reto: str) -> None:
    _, sections = fs12_sections(reto)
    requisitos = "\n".join(sections["Requisitos"]).lower()
    assert "aprueba" in requisitos or "aprobación" in requisitos
    assert "publica" in requisitos
    assert "empresa" in requisitos


def test_el_precio_del_modelo_cita_el_ledger_con_fecha(reto: str) -> None:
    cited = [
        row
        for row in _rows(reto, "Números")
        if any(url in row[3] for url in FS12_LEDGER_PRICE_URLS) and "2026-12-16" in row[3]
    ]
    assert len(cited) >= 2, "precio de entrada y de salida con URL del ledger y fecha"


def test_plan_de_falla_cubre_el_limite_de_tasa(reto: str) -> None:
    failures = [row[0].lower() for row in _rows(reto, "Plan de falla")]
    assert any(re.search(r"429|demasiadas peticiones|límite de tasa", failure) for failure in failures)


def test_el_costo_total_respeta_el_tope(reto: str) -> None:
    total = _rows(reto, "Presupuesto por petición")[-1]
    cost = fs12_money(total[2])
    caps = [fs12_money(row[1]) for row in _rows(reto, "Números") if "tope" in row[0].lower()]
    caps = [cap for cap in caps if cap is not None]
    assert cost is not None
    assert caps, "registra en ## Números el tope de costo por borrador"
    assert cost <= min(caps)

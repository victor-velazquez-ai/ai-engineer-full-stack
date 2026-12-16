"""FS12: cifras, fallas, compensaciones, copias y mutantes del verificador.

Pruebas puras. Los dos casos resueltos hacen de documento válido: cada uno se
verifica contra la plantilla y el otro caso, y cada mutante se aplica sobre él.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from scripts.check import (
    FS12_HEADERS,
    FS12_LEDGER_PRICE_URLS,
    FS12_MUTATIONS,
    fs12_challenge_is_substantive,
    fs12_errors,
    fs12_examples,
    fs12_money,
    fs12_mutate,
    fs12_registered,
    fs12_sections,
    fs12_table,
    fs12_text_quantities,
    fs12_tradeoffs,
)


ROOT = Path(__file__).resolve().parents[2]
CASES = ("caso-criba.md", "caso-rag.md")


@pytest.fixture(scope="module")
def docs() -> dict[str, str]:
    examples, missing = fs12_examples(ROOT)
    assert missing == []
    return examples


def _others(docs: dict[str, str], name: str) -> dict[str, str]:
    return {other: text for other, text in docs.items() if other != name}


def _rows(text: str, title: str) -> list[list[str]]:
    _, sections = fs12_sections(text)
    table = fs12_table(sections[title])
    assert table is not None and table[0] == FS12_HEADERS[title]
    return table[1]


def _replace(text: str, before: str, after: str) -> str:
    assert text.count(before) == 1, before
    return text.replace(before, after)


# Los dos casos


@pytest.mark.parametrize("name", CASES)
def test_los_dos_casos_pasan_el_verificador_completo(docs: dict[str, str], name: str) -> None:
    assert fs12_errors(docs[name], _others(docs, name)) == {}


@pytest.mark.parametrize("name", CASES)
def test_los_precios_de_los_casos_citan_el_ledger_con_fecha(docs: dict[str, str], name: str) -> None:
    prices = [row for row in _rows(docs[name], "Números") if row[0].startswith("precio de")]
    assert {row[0].split("`")[1] for row in prices} == {"claude-sonnet-5-5", "gpt-6.2-sol"}
    for row in prices:
        assert any(url in row[3] for url in FS12_LEDGER_PRICE_URLS)
        assert "2026-12-16" in row[3]


def test_caso_rag_es_ficticio_y_sin_precision_falsa(docs: dict[str, str]) -> None:
    rag = docs["caso-rag.md"]
    assert rag.splitlines()[0].endswith("caso ficticio")
    assert "**Caso ficticio.**" in rag
    assert "ECPU" not in rag
    assert "0.010001" not in rag and "0.0100008723" not in rag
    assert "≈US$0.010 por consulta antes de costos base" in rag
    values = {row[1] for row in _rows(rag, "Números")}
    for value in ("10", "4", "3,000", "400", "US$0.02", "US$0.010", "US$0.0000004", "US$0.0000000023"):
        assert value in values


def test_la_cuenta_del_caso_rag_cuadra(docs: dict[str, str]) -> None:
    rows = {row[0]: fs12_money(row[1]) for row in _rows(docs["caso-rag.md"], "Números")}
    model = (3000 * rows["precio de entrada de `claude-sonnet-5-5`"] + 400 * rows["precio de salida de `claude-sonnet-5-5`"]) / 1_000_000
    assert model == rows["costo del modelo por consulta"]
    query = rows["tarifa de la instancia de base de datos"] / (100 * 3600)
    assert query.quantize(Decimal("0.00000001")) == rows["consulta a la base de datos, amortizada"]
    exact = model + rows["lectura de un objeto"] + rows["lectura simple de caché, hasta 1 KB"] + rows["consulta a la base de datos, amortizada"]
    total = fs12_money(_rows(docs["caso-rag.md"], "Presupuesto por petición")[-1][2])
    assert exact.quantize(Decimal("0.001")) == total
    assert total <= rows["presupuesto por consulta, tope"]


# Cifras del texto


def test_cantidades_con_unidad_del_texto() -> None:
    text = (
        "Pico de 20 CV/s y p95 ≤500 ms. Cuesta US$0.009 y usa 2,000 tokens.\n"
        "No son cantidades: gpt-6.2-sol, claude-sonnet-5-5, 2026-12-16, p99, minuto 1, el código 429,\n"
        "https://ejemplo.com/50ms y <!-- 45 ms -->.\n"
    )
    assert [shown for shown, _ in fs12_text_quantities(text)] == ["20 CV/s", "500 ms", "US$0.009", "2,000 tokens"]


def test_las_cifras_se_comparan_sin_formato_y_el_dinero_aparte() -> None:
    registered = fs12_registered(
        [
            ["tokens", "2,000", "tokens", "ejemplo docente"],
            ["costo", "US$0.010", "por consulta", "ejemplo docente"],
            ["mes", "13,500", "US$/mes", "ejemplo docente"],
        ]
    )
    for _, key in fs12_text_quantities("2000 tokens, US$0.01 y US$13,500"):
        assert key in registered
    assert all(key not in registered for _, key in fs12_text_quantities("0.010 s y 13,500 ms"))


def test_cifra_fuera_de_numeros(docs: dict[str, str]) -> None:
    broken = _replace(docs["caso-criba.md"], "- Pico de 20 CV/s.\n", "- Pico de 20 CV/s y 45 borradores.\n")
    errors = fs12_errors(broken, _others(docs, "caso-criba.md"))
    assert list(errors) == ["cifras"]
    assert "«45 borradores»" in errors["cifras"]


def test_una_cifra_dentro_de_un_comentario_no_cuenta(docs: dict[str, str]) -> None:
    commented = _replace(docs["caso-criba.md"], "- Pico de 20 CV/s.\n", "- Pico de 20 CV/s. <!-- 45 ms -->\n")
    assert fs12_errors(commented, _others(docs, "caso-criba.md")) == {}


# Plan de falla y compensaciones


def test_plan_de_falla_con_otra_tabla(docs: dict[str, str]) -> None:
    broken = _replace(docs["caso-rag.md"], "| falla | señal | respuesta | qué ve el usuario |", "| falla | respuesta |")
    errors = fs12_errors(broken, _others(docs, "caso-rag.md"))
    assert list(errors) == ["falla del modelo"]
    assert "necesita la tabla" in errors["falla del modelo"]


def test_una_sola_compensacion(docs: dict[str, str]) -> None:
    second = (
        "- **Modelo de respaldo.** **Ganamos:** disponibilidad cuando el proveedor\n"
        "  principal falla. **Pagamos:** el esquema, la calidad o el costo pueden\n"
        "  cambiar; sólo entra tras evals y queda rotulado en cada perfil.\n"
    )
    broken = _replace(docs["caso-criba.md"], second, "")
    assert fs12_errors(broken, _others(docs, "caso-criba.md")) == {
        "compensaciones": "hay 1 compensación con **Ganamos:** y **Pagamos:**; se necesitan al menos dos"
    }


def test_compensacion_sin_pagamos_no_cuenta(docs: dict[str, str]) -> None:
    broken = _replace(docs["caso-rag.md"], "**Pagamos:** la clave", "**Perdemos:** la clave")
    assert list(fs12_errors(broken, _others(docs, "caso-rag.md"))) == ["compensaciones"]


def test_ganamos_o_pagamos_vacios_no_cuentan() -> None:
    lines = [
        "- **A.** **Ganamos:** **Pagamos:** algo.",
        "- **B.** **Ganamos:** algo. **Pagamos:**",
        "- **C.** **Ganamos:** velocidad.",
        "  **Pagamos:** memoria.",
    ]
    assert fs12_tradeoffs(lines) == ["- **C.** **Ganamos:** velocidad. **Pagamos:** memoria."]


# Copias


def test_una_copia_con_otro_formato_no_engana(docs: dict[str, str]) -> None:
    rag = docs["caso-rag.md"]
    disguised = fs12_mutate(rag, "cambio-vacio", {"caso-rag.md": rag})
    assert disguised != rag
    assert fs12_errors(disguised, {}) == {}
    assert list(fs12_errors(disguised, {"caso-rag.md": rag})) == ["copia"]


# Mutantes


MUTANT_RULES = {
    "seccion-faltante": "estructura",
    "fila-sin-procedencia": "números",
    "cifra-sin-registro": "cifras",
    "sin-falla-del-modelo": "falla del modelo",
    "documento-vacio": "vacías",
    "copia-de-ejemplo": "copia",
    "cambio-vacio": "copia",
}


def test_los_mutantes_cubren_el_plan() -> None:
    assert set(FS12_MUTATIONS) == {*MUTANT_RULES, "assert-true"}


@pytest.mark.parametrize("name", CASES)
@pytest.mark.parametrize(("mutation", "rule"), sorted(MUTANT_RULES.items()))
def test_cada_mutante_rompe_exactamente_su_regla(docs: dict[str, str], name: str, mutation: str, rule: str) -> None:
    examples = _others(docs, name)
    mutated = fs12_mutate(docs[name], mutation, examples)
    assert mutated != docs[name]
    assert list(fs12_errors(mutated, examples)) == [rule]


def test_mutante_desconocido_falla_fuerte(docs: dict[str, str]) -> None:
    with pytest.raises(AssertionError):
        fs12_mutate(docs["caso-rag.md"], "otro", {})


CHALLENGE = '''
from scripts.check import fs12_errors, fs12_examples
RETO = "docs/diseno/reto.md"
def test_reto():
    text = open(RETO, encoding="utf-8").read()
    assert fs12_errors(text, fs12_examples(".")[0]) == {}
    assert "streaming" in text
    assert "tiempo al primer token" in text
    assert "límite de tasa" in text
    assert "Plan de falla" in text
    assert "Ganamos" in text
    assert "Pagamos" in text
    assert "caso ficticio" in text
'''


def test_assert_true_no_es_una_prueba_del_reto() -> None:
    assert fs12_challenge_is_substantive(CHALLENGE)
    assert not fs12_challenge_is_substantive("def test_vacio():\n    assert True\n")
    assert not fs12_challenge_is_substantive(CHALLENGE + "\nimport pytest\npytest.skip('luego')\n")
    assert not fs12_challenge_is_substantive(CHALLENGE.replace('"caso ficticio" in text', "True"))
    assert not fs12_challenge_is_substantive("def test_roto(:\n")

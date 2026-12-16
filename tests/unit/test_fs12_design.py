"""FS12: plantilla, rúbrica, casos resueltos y reglas del verificador.

Pruebas puras: Markdown y biblioteca estándar, sin red ni servicios. Un caso
resuelto hace de documento válido; el reto no se resuelve aquí.
"""

from __future__ import annotations

import re
from decimal import Decimal
from pathlib import Path

import pytest

from scripts.check import (
    FS12_HEADERS,
    FS12_LEDGER_PRICE_URLS,
    FS12_REQUIREMENTS,
    FS12_SECTIONS,
    _fs12_argument,
    fs12_errors,
    fs12_examples,
    fs12_money,
    fs12_sections,
    fs12_table,
    fs12_valid_source,
)


ROOT = Path(__file__).resolve().parents[2]
DISENO = ROOT / "docs" / "diseno"


def _read(name: str) -> str:
    return (DISENO / name).read_text(encoding="utf-8")


@pytest.fixture
def plantilla() -> str:
    return _read("plantilla.md")


@pytest.fixture
def criba() -> str:
    return _read("caso-criba.md")


@pytest.fixture
def examples_for_criba(plantilla: str) -> dict[str, str]:
    """La plantilla es un ejemplo prohibido; el caso mismo no, porque es el documento válido."""
    return {"plantilla.md": plantilla}


def _replace(text: str, before: str, after: str) -> str:
    assert text.count(before) == 1, before
    return text.replace(before, after)


def _rows(text: str, title: str) -> list[list[str]]:
    _, sections = fs12_sections(text)
    table = fs12_table(sections[title])
    assert table is not None and table[0] == FS12_HEADERS[title]
    return table[1]


# Plantilla y rúbrica


def test_plantilla_tiene_las_secciones_exactas_en_orden(plantilla: str) -> None:
    headings, sections = fs12_sections(plantilla)
    assert headings == [*FS12_SECTIONS, "Pedírselo a un agente"]
    subsections = re.findall(r"(?m)^### (.+)$", "\n".join(sections["Requisitos"]))
    assert tuple(subsections) == FS12_REQUIREMENTS


def test_plantilla_trae_las_tres_tablas_vacias(plantilla: str) -> None:
    _, sections = fs12_sections(plantilla)
    for title, header in FS12_HEADERS.items():
        assert fs12_table(sections[title]) == (header, [])
    compensaciones = "\n".join(re.findall(r"<!--.*?-->", plantilla, re.S))
    assert "**Ganamos:**" in compensaciones and "**Pagamos:**" in compensaciones


def test_plantilla_no_trae_cifras(plantilla: str) -> None:
    assert re.findall(r"\d", plantilla) == []


def test_plantilla_termina_con_los_seis_puntos_para_un_agente(plantilla: str) -> None:
    _, sections = fs12_sections(plantilla)
    points = [line for line in sections["Pedírselo a un agente"] if line.startswith("- ")]
    assert len(points) == 6
    joined = " ".join(points)
    for topic in ("requisitos", "presupuesto", "falla", "límites de tasa", "costo mensual", "métricas"):
        assert topic in joined


def test_plantilla_sola_queda_vacia_y_nunca_pasa(plantilla: str) -> None:
    errors = fs12_errors(plantilla, {})
    assert list(errors) == ["vacías"]
    for title in FS12_SECTIONS:
        assert f"## {title}" in errors["vacías"]
    assert "copia" in fs12_errors(plantilla, {"plantilla.md": plantilla})


def test_rubrica_marca_quien_revisa_y_lo_que_no_juzga() -> None:
    rubrica = _read("rubrica.md")
    for criterion in (
        "estructura",
        "procedencia de cada número",
        "presupuesto por petición",
        "plan de falla del modelo",
        "dos compensaciones",
        "métricas",
        "defensa en cinco minutos",
    ):
        assert f"| {criterion} |" in rubrica
    assert "| verificador |" in rubrica and "| persona |" in rubrica
    assert re.search(r"No juzga.*estilo.*correcta", rubrica, re.S)


# Caso 1: Criba Intake


def test_caso_criba_pasa_el_verificador(criba: str, examples_for_criba: dict[str, str]) -> None:
    assert fs12_errors(criba, examples_for_criba) == {}


def test_caso_criba_es_ficticio_y_usa_los_numeros_del_plan(criba: str) -> None:
    assert criba.splitlines()[0].endswith("caso ficticio")
    assert "**Caso ficticio.**" in criba
    values = {row[1] for row in _rows(criba, "Números")}
    for value in ("10,000", "50,000", "20", "2,000", "500", "US$0.009", "US$13,500", "US$72.08"):
        assert value in values
    assert "ECPU" not in criba


def test_cada_precio_del_caso_criba_cita_su_pagina_y_fecha(criba: str) -> None:
    prices = [row for row in _rows(criba, "Números") if row[0].startswith("precio")]
    assert len(prices) == 4
    for row in prices:
        assert any(url in row[3] for url in FS12_LEDGER_PRICE_URLS)
        assert "2026-12-16" in row[3]
        assert fs12_money(row[1]) in {Decimal("2.00"), Decimal("10.00")}


def test_la_cuenta_del_caso_criba_cuadra(criba: str) -> None:
    rows = {row[0]: row for row in _rows(criba, "Números")}
    entrada = fs12_money(rows["precio de entrada de `claude-sonnet-5-5`"][1])
    salida = fs12_money(rows["precio de salida de `claude-sonnet-5-5`"][1])
    llamada = (2000 * entrada + 500 * salida) / 1_000_000
    assert llamada == fs12_money(rows["costo del modelo por extracción"][1])
    assert llamada * 50_000 * 30 == fs12_money(rows["costo del modelo al mes"][1])
    budget = _rows(criba, "Presupuesto por petición")
    assert budget[-1][0] == "total"
    assert fs12_money(budget[-1][2]) == llamada


# Reglas del verificador


@pytest.mark.parametrize(
    ("cell", "valid"),
    [
        ("ejemplo docente", True),
        ("Ejemplo docente: 2,000 × US$2.00", True),
        ("[precios](https://platform.claude.com/docs/en/about-claude/pricing), 2026-12-16", True),
        ("https://platform.openai.com/pricing/ 2026-12-16", True),
        ("https://platform.openai.com/pricing/", False),
        ("https://platform.openai.com/pricing/ 2026-13-40", False),
        ("https://ejemplo.com/2026-12-16", False),
        ("precios de diciembre, 2026-12-16", False),
        ("", False),
    ],
)
def test_procedencia_valida(cell: str, valid: bool) -> None:
    assert fs12_valid_source(cell) is valid


def test_seccion_faltante_rompe_la_estructura(criba: str, examples_for_criba: dict[str, str]) -> None:
    broken = _replace(criba, "## Métricas\n", "## Indicadores\n")
    errors = fs12_errors(broken, examples_for_criba)
    assert list(errors) == ["estructura"]
    assert "## Métricas" in errors["estructura"]


def test_secciones_fuera_de_orden_rompen_la_estructura(criba: str, examples_for_criba: dict[str, str]) -> None:
    broken = _replace(criba, "## Supuestos\n", "## Supuesto\n") + "\n## Supuestos\n\n- Tarde.\n"
    assert "orden" in fs12_errors(broken, examples_for_criba)["estructura"]


def test_requisitos_sin_restricciones_rompe_la_estructura(criba: str, examples_for_criba: dict[str, str]) -> None:
    broken = _replace(criba, "### Restricciones\n", "### Límites\n")
    assert fs12_errors(broken, examples_for_criba) == {
        "estructura": "## Requisitos necesita ### Restricciones"
    }


def test_un_comentario_no_cuenta_como_contenido(criba: str, examples_for_criba: dict[str, str]) -> None:
    _, sections = fs12_sections(criba)
    body = "\n".join(sections["Preguntas abiertas"]).strip()
    broken = _replace(criba, body, "<!-- pendiente -->")
    assert fs12_errors(broken, examples_for_criba) == {"vacías": "sin contenido en ## Preguntas abiertas"}


def test_fila_de_numeros_sin_procedencia(criba: str, examples_for_criba: dict[str, str]) -> None:
    broken = _replace(criba, "| pico de llegada | 20 | CV/s | ejemplo docente |", "| pico de llegada | 20 | CV/s |  |")
    errors = fs12_errors(broken, examples_for_criba)
    assert list(errors) == ["números"]
    assert "«pico de llegada»" in errors["números"]


def test_precio_con_url_pero_sin_fecha(criba: str, examples_for_criba: dict[str, str]) -> None:
    broken = criba.replace("(https://platform.openai.com/pricing/), 2026-12-16", "(https://platform.openai.com/pricing/)")
    errors = fs12_errors(broken, examples_for_criba)
    assert list(errors) == ["números"]
    assert "gpt-6.2-sol" in errors["números"]


def test_fila_de_numeros_sin_unidad_ni_cifra(criba: str, examples_for_criba: dict[str, str]) -> None:
    broken = _replace(criba, "| días por mes | 30 | días |", "| días por mes | treinta |  |")
    message = fs12_errors(broken, examples_for_criba)["números"]
    assert "valor sin cifra en «días por mes»" in message
    assert "sin unidad en «días por mes»" in message


def test_tabla_de_numeros_con_otro_encabezado(criba: str, examples_for_criba: dict[str, str]) -> None:
    broken = _replace(criba, "| concepto | valor | unidad | procedencia |", "| concepto | valor | fuente |")
    assert "necesita la tabla" in fs12_errors(broken, examples_for_criba)["números"]


def test_paso_del_presupuesto_sin_unidad_ni_procedencia(criba: str, examples_for_criba: dict[str, str]) -> None:
    broken = _replace(
        criba,
        "| leer el PDF y armar el prompt | 1 s | — | ejemplo docente |",
        "| leer el PDF y armar el prompt | 1 | 0.001 | |",
    )
    message = fs12_errors(broken, examples_for_criba)["presupuesto"]
    assert "latencia sin ms ni s en «leer el PDF y armar el prompt»" in message
    assert "costo sin US$" in message
    assert "sin procedencia" in message


def test_presupuesto_sin_fila_total(criba: str, examples_for_criba: dict[str, str]) -> None:
    broken = _replace(criba, "| total | 23.9 s |", "| suma | 23.9 s |")
    assert list(fs12_errors(broken, examples_for_criba)) == ["total"]


def test_total_sin_costo(criba: str, examples_for_criba: dict[str, str]) -> None:
    broken = _replace(criba, "| total | 23.9 s | ≈US$0.009 |", "| total | 23.9 s | — |")
    assert fs12_errors(broken, examples_for_criba) == {
        "total": "la fila total necesita latencia en ms o s y costo en US$"
    }


def test_una_copia_del_caso_no_pasa(criba: str) -> None:
    errors = fs12_errors(criba, {"caso-criba.md": criba})
    assert list(errors) == ["copia"]
    assert "caso-criba.md" in errors["copia"]


def test_verificador_lee_la_plantilla_y_los_casos_del_repo() -> None:
    examples, missing = fs12_examples(ROOT)
    assert missing == []
    assert {"plantilla.md", "caso-criba.md"} <= set(examples)


@pytest.mark.parametrize(
    ("argv", "expected"),
    [
        (["--solo-reto"], None),
        (["--solo-reto", "docs/diseno/reto.md"], "docs/diseno/reto.md"),
        (["--solo-reto", "--otro"], None),
    ],
)
def test_ruta_opcional_del_reto(argv: list[str], expected: str | None) -> None:
    assert _fs12_argument(argv) == expected

"""Reglas de calidad puras para que el reto no necesite DuckDB."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Callable, Mapping, Sequence


Record = Mapping[str, object]
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@dataclass(frozen=True)
class QualityRule:
    rule_id: str
    reason: str
    predicate: Callable[[Record], bool]


def _present(record: Record, field: str) -> bool:
    value = record.get(field)
    return value is not None and str(value).strip() != ""


def _required(record: Record) -> bool:
    required = (
        "tenant_id",
        "extraction_id",
        "candidate_id",
        "source_ref",
        "corrected_profile",
    )
    return all(_present(record, field) for field in required)


def _email_valid(record: Record) -> bool:
    return bool(EMAIL_PATTERN.fullmatch(str(record.get("email", ""))))


def _corrected_at_valid(record: Record) -> bool:
    try:
        datetime.fromisoformat(str(record.get("corrected_at", "")).replace("Z", "+00:00"))
    except ValueError:
        return False
    return True


def _years_valid(record: Record) -> bool:
    try:
        years = int(str(record.get("raw_years_experience", "")))
    except ValueError:
        return False
    return 0 <= years <= 80


REQUIRED_RULE = QualityRule(
    rule_id="required_fields",
    reason="Falta un campo requerido",
    predicate=_required,
)
EMAIL_RULE = QualityRule(
    rule_id="email_valid",
    reason="El correo no cumple la forma local@dominio",
    predicate=_email_valid,
)
CORRECTED_AT_RULE = QualityRule(
    rule_id="corrected_at_valid",
    reason="corrected_at no es una fecha ISO 8601",
    predicate=_corrected_at_valid,
)
YEARS_RULE = QualityRule(
    rule_id="years_experience_valid",
    reason="raw_years_experience no es un entero entre 0 y 80",
    predicate=_years_valid,
)

QUALITY_RULES: tuple[QualityRule, ...] = (
    REQUIRED_RULE,
    EMAIL_RULE,
    CORRECTED_AT_RULE,
    YEARS_RULE,
)

# Perfil que el alumno completa en fs8-final. Los checkpoints dat-s1/dat-s2
# conservan aquí la misma regla probada que usa la canalización.
CHALLENGE_RULES: tuple[QualityRule, ...] = (
    REQUIRED_RULE,
    # TODO(reto-fs8): agrega aquí la regla de correo sin rechazar example.com.
    CORRECTED_AT_RULE,
    YEARS_RULE,
)


def failed_rule(
    record: Record, rules: Sequence[QualityRule] = QUALITY_RULES
) -> QualityRule | None:
    """Devuelve la primera regla fallida, con un orden público y estable."""
    return next((rule for rule in rules if not rule.predicate(record)), None)


def evaluate_records(
    records: Sequence[Record], rules: Sequence[QualityRule] = QUALITY_RULES
) -> dict[str, list[dict[str, object]]]:
    """Separa cuarentena y deduplica ganadores sin depender del motor SQL."""
    valid: list[dict[str, object]] = []
    quarantine: list[dict[str, object]] = []
    for source in records:
        record = dict(source)
        rule = failed_rule(record, rules)
        if rule is not None:
            quarantine.append(
                {
                    **record,
                    "rule_id": rule.rule_id,
                    "reason": rule.reason,
                    "source_ref": record.get("source_ref"),
                }
            )
        else:
            valid.append(record)

    ordered = sorted(
        valid,
        key=lambda item: (
            str(item["tenant_id"]),
            str(item["extraction_id"]),
            str(item["corrected_at"]),
            str(item["record_id"]),
        ),
        reverse=True,
    )
    winners: dict[tuple[str, str], dict[str, object]] = {}
    duplicates: list[dict[str, object]] = []
    for record in ordered:
        key = (str(record["tenant_id"]), str(record["extraction_id"]))
        if key in winners:
            duplicates.append(record)
        else:
            winners[key] = record
    silver = sorted(winners.values(), key=lambda item: str(item["record_id"]))
    return {"silver": silver, "quarantine": quarantine, "duplicates": duplicates}

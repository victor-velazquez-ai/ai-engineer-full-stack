"""Checks mínimos que una revisión de Criba Intake debe declarar."""

from __future__ import annotations

from collections.abc import Collection


REQUIRED_REVIEW_CHECKS: tuple[str, ...] = (
    "scope-clear",
    "tests-green",
    "tenant-isolation",
    "no-secrets",
)


def review_ready(evidence: Collection[str]) -> bool:
    """Indica si la evidencia cubre todos los checks requeridos."""

    return set(REQUIRED_REVIEW_CHECKS).issubset(evidence)

"""Reto FS9: política mínima del trabajador y plan de costos con presupuesto y alarma.

Todo es JSON local: no hay cuenta, consola, CLI ni red de AWS (SIMULACIÓN).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest


pytestmark = [pytest.mark.challenge, pytest.mark.fs9_challenge]

INFRA = Path(__file__).resolve().parents[2] / "infra"


def _load(name: str) -> dict:
    return json.loads((INFRA / name).read_text(encoding="utf-8"))


def _as_list(value: object) -> list:
    return value if isinstance(value, list) else [value]


def _pairs(policy: dict) -> set[tuple[str, str]]:
    return {
        (action, resource)
        for statement in policy["Statement"]
        for action in _as_list(statement["Action"])
        for resource in _as_list(statement["Resource"])
    }


def _approved(process: str) -> set[tuple[str, str]]:
    inventory = _load("access-inventory.json")
    return {
        (item["action"], resource)
        for item in inventory["processes"][process]["target"]
        for resource in _as_list(item["resource"])
    }


def test_politica_del_trabajador_sin_comodines() -> None:
    policy = _load("worker-policy.json")

    assert policy["Version"] == "2012-10-17"
    assert all(statement["Effect"] == "Allow" for statement in policy["Statement"])
    assert all(
        set(statement) <= {"Sid", "Effect", "Action", "Resource"}
        for statement in policy["Statement"]
    )
    assert [action for action, _ in _pairs(policy) if "*" in action] == []
    assert [resource for _, resource in _pairs(policy) if resource == "*"] == []


def test_politica_del_trabajador_es_exactamente_la_aprobada() -> None:
    pairs = _pairs(_load("worker-policy.json"))
    approved = _approved("worker")

    assert sorted(pairs - approved) == [], "permisos de más"
    assert sorted(approved - pairs) == [], "permisos necesarios ausentes"


def test_el_trabajador_borra_solo_en_su_cola() -> None:
    pairs = _pairs(_load("worker-policy.json"))
    queue = next(resource for action, resource in _approved("worker") if action == "sqs:ReceiveMessage")

    assert ("sqs:DeleteMessage", queue) in pairs
    assert {resource for action, resource in pairs if action.startswith("sqs:")} == {queue}


def test_el_trabajador_solo_lee_la_credencial_de_la_base() -> None:
    pairs = _pairs(_load("worker-policy.json"))
    secrets = {resource for action, resource in pairs if action.startswith("secretsmanager:")}

    assert secrets == {resource for action, resource in _approved("worker") if action.startswith("secretsmanager:")}
    assert len(secrets) == 1


def test_la_plantilla_usa_la_misma_politica_del_trabajador() -> None:
    role = _load("template.json")["Resources"]["WorkerTaskRole"]["Properties"]

    assert len(role["Policies"]) == 1
    assert role["Policies"][0]["PolicyDocument"] == _load("worker-policy.json")


def test_plan_de_costos_tiene_presupuesto_sobre_el_total() -> None:
    plan = _load("cost-plan.json")
    budget = plan.get("budget")
    template = _load("template.json")["Resources"]["MonthlyBudget"]["Properties"]["Budget"]

    assert budget, "falta el presupuesto"
    assert budget["type"] == "COST" and budget["period"] == "MONTHLY"
    assert budget["limit_usd"] >= plan["total_monthly_usd"]
    assert budget["limit_usd"] == template["BudgetLimit"]["Amount"]
    assert "ACTUAL" in {notification["type"] for notification in budget["notifications"]}


def test_plan_de_costos_tiene_alarma_de_la_cola_de_fallidos() -> None:
    alarm = _load("cost-plan.json").get("alarm")
    resources = _load("template.json")["Resources"]

    assert alarm, "falta la alarma"
    assert alarm["queue"] == resources["JobsDeadLetterQueue"]["Properties"]["QueueName"]
    assert alarm["metric"] == resources["DeadLetterAlarm"]["Properties"]["MetricName"]
    assert alarm["threshold"] >= 1

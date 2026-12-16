"""FS9: plan de costos, plantilla CloudFormation y verificador, sin AWS ni red."""

from __future__ import annotations

import copy
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path

import pytest

from scripts.check import (
    FS9_LEDGER_PRICES,
    FS9_TEMPLATE_TYPES,
    fs9_cost_controls_errors,
    fs9_cost_plan_errors,
    fs9_errors,
    fs9_formula,
    fs9_read_json,
    fs9_template_errors,
    fs9_template_file_errors,
)


ROOT = Path(__file__).resolve().parents[2]
INFRA = ROOT / "infra"


@pytest.fixture
def plan() -> dict:
    return fs9_read_json(INFRA / "cost-plan.json")


@pytest.fixture
def template() -> dict:
    return fs9_read_json(INFRA / "template.json")


@pytest.fixture
def inventory() -> dict:
    return fs9_read_json(INFRA / "access-inventory.json")


def _line(plan: dict, line_id: str) -> dict:
    return next(line for line in plan["lines"] if line["id"] == line_id)


def test_plan_tiene_region_fecha_y_total_que_cuadra(plan: dict) -> None:
    assert fs9_cost_plan_errors(plan) == []
    assert plan["region"] == "us-east-1"
    assert plan["consulted_on"] == "2026-12-16"
    assert sum(line["subtotal_usd"] for line in plan["lines"]) == plan["total_monthly_usd"]


def test_plan_distingue_hora_gb_mes_solicitud_y_token(plan: dict) -> None:
    units = {line["unit"] for line in plan["lines"]}
    assert {"hora", "GB-mes", "1,000 solicitudes", "millón de tókenes"} <= units
    assumption_units = " ".join(item["unit"] for item in plan["assumptions"])
    for family in ("hora", "GB-mes", "solicitud", "tóken"):
        assert family in assumption_units


def test_solo_precios_del_ledger_se_presentan_como_verificados(plan: dict) -> None:
    for line in plan["lines"]:
        triple = (line["price_source"]["url"], line["unit"], line["unit_price_usd"])
        if line["ejemplo_docente"]:
            assert line["note"]
        else:
            assert triple in FS9_LEDGER_PRICES
    for line_id in ("rds-instancia", "rds-almacenamiento", "balanceador"):
        assert _line(plan, line_id)["ejemplo_docente"] is True


def test_bedrock_usa_la_tarifa_del_perfil_us_y_el_presupuesto_cubre_la_cuenta(plan: dict) -> None:
    entrada, salida = _line(plan, "modelo-entrada"), _line(plan, "modelo-salida")
    assert (entrada["unit_price_usd"], salida["unit_price_usd"]) == (Decimal("2.20"), Decimal("11.00"))
    assert entrada["ejemplo_docente"] is False and salida["ejemplo_docente"] is False
    assert "Geo/In-Region" in entrada["modality"]
    assert "AWS Marketplace" in plan["billing_note"]
    assert plan["total_monthly_usd"] == Decimal("96.75")


def test_formula_solo_acepta_aritmetica_de_supuestos() -> None:
    values = {"horas": Decimal(730), "tareas": Decimal(2)}
    assert fs9_formula("horas * 3600 * tareas / 2", values) == Decimal(2628000)
    with pytest.raises(ValueError, match="supuesto desconocido"):
        fs9_formula("horas * cpu", values)
    with pytest.raises(ValueError, match="no permitida"):
        fs9_formula("__import__('os')", values)


PLAN_MUTATIONS: dict[str, tuple[Callable[[dict], object], str]] = {
    "otra-region": (lambda p: p.update(region="us-west-2"), "región"),
    "otra-fecha": (lambda p: p.update(consulted_on="2026-11-01"), "fecha de consulta"),
    "promete-ahorro": (lambda p: p.update(total_note="Bedrock da un ahorro seguro."), "ahorro"),
    "supuesto-sin-unidad": (lambda p: p["assumptions"][0].update(unit=""), "unidad y descripción"),
    "sin-supuesto-de-tokens": (
        lambda p: [item.update(unit="palabra") for item in p["assumptions"] if "tóken" in item["unit"]],
        "unidad tóken",
    ),
    "unidad-desconocida": (lambda p: _line(p, "modelo-entrada").update(unit="tokens"), "unidad de cobro"),
    "precio-inventado": (
        lambda p: _line(p, "fargate-vcpu").update(unit_price_usd=Decimal("0.00001"), subtotal_usd=Decimal("13.14")),
        "sin fuente verificada",
    ),
    "sin-rotulo": (lambda p: _line(p, "rds-instancia").pop("ejemplo_docente"), "ejemplo_docente"),
    "ejemplo-sin-nota": (lambda p: _line(p, "balanceador").pop("note"), "nota"),
    "fuente-sin-fecha": (lambda p: _line(p, "secretos")["price_source"].pop("consulted_on"), "fecha"),
    "subtotal-mal": (lambda p: _line(p, "secretos").update(subtotal_usd=Decimal("0.40")), "subtotal"),
    "total-descuadrado": (lambda p: p.update(total_monthly_usd=Decimal("80.00")), "no cuadra"),
    "precio-del-perfil-global": (
        lambda p: _line(p, "modelo-entrada").update(unit_price_usd=Decimal("2.00"), subtotal_usd=Decimal("18.00")),
        "sin fuente verificada",
    ),
    "supuesto-cambiado": (
        lambda p: next(item for item in p["assumptions"] if item["id"] == "cvs_por_mes").update(value=6000),
        "no sale de sus supuestos",
    ),
    "sin-exclusiones": (lambda p: p.update(excluded=[]), "excluded"),
}


@pytest.mark.parametrize("mutation", sorted(PLAN_MUTATIONS))
def test_verificador_rechaza_planes_rotos(plan: dict, mutation: str) -> None:
    broken = copy.deepcopy(plan)
    change, expected = PLAN_MUTATIONS[mutation]
    change(broken)
    errors = fs9_cost_plan_errors(broken)
    assert any(expected in error for error in errors), errors


def _controls_from(template: dict) -> dict[str, dict]:
    """Traduce el presupuesto y la alarma de la plantilla al formato del plan."""
    resources = template["Resources"]
    budget = resources["MonthlyBudget"]["Properties"]
    alarm = resources["DeadLetterAlarm"]["Properties"]
    return {
        "budget": {
            "name": budget["Budget"]["BudgetName"],
            "type": budget["Budget"]["BudgetType"],
            "period": budget["Budget"]["TimeUnit"],
            "limit_usd": budget["Budget"]["BudgetLimit"]["Amount"],
            "notifications": [
                {
                    "type": item["Notification"]["NotificationType"],
                    "threshold_percent": item["Notification"]["Threshold"],
                    "subscriber": item["Subscribers"][0]["Address"],
                }
                for item in budget["NotificationsWithSubscribers"]
            ],
        },
        "alarm": {
            "name": alarm["AlarmName"],
            "namespace": alarm["Namespace"],
            "metric": alarm["MetricName"],
            "queue": alarm["Dimensions"][0]["Value"],
            "statistic": alarm["Statistic"],
            "period_seconds": alarm["Period"],
            "evaluation_periods": alarm["EvaluationPeriods"],
            "threshold": alarm["Threshold"],
            "comparison": alarm["ComparisonOperator"],
        },
    }


CONTROL_MUTATIONS: dict[str, tuple[Callable[[dict], object], str]] = {
    "sin-presupuesto": (lambda p: p.pop("budget"), "falta el presupuesto"),
    "sin-alarma": (lambda p: p.pop("alarm"), "falta la alarma"),
    "presupuesto-vacio": (lambda p: p.update(budget={}), "falta el presupuesto"),
    "alarma-vacia": (lambda p: p.update(alarm={}), "falta la alarma"),
    "presupuesto-bajo": (lambda p: p["budget"].update(limit_usd=50), "debajo del total"),
    "sin-aviso-real": (
        lambda p: p["budget"].update(notifications=[n for n in p["budget"]["notifications"] if n["type"] != "ACTUAL"]),
        "ACTUAL",
    ),
    "correo-real": (lambda p: p["budget"]["notifications"][0].update(subscriber="finanzas@empresa.mx"), "ficticio"),
    "alarma-en-cola-principal": (lambda p: p["alarm"].update(queue="criba-intake-cvs"), "cola de fallidos"),
    "umbral-cero": (lambda p: p["alarm"].update(threshold=0), "al menos un mensaje"),
    "aviso-real-sin-margen": (lambda p: p["budget"].update(limit_usd=120), "salta con el gasto estimado"),
    "presupuesto-solo-bedrock": (
        lambda p: p["budget"].update(filters={"service": "Amazon Bedrock"}),
        "toda la cuenta",
    ),
}


def test_controles_traducidos_de_la_plantilla_pasan(plan: dict, template: dict) -> None:
    complete = plan | _controls_from(template)
    assert fs9_cost_controls_errors(complete, template) == []


@pytest.mark.parametrize("mutation", sorted(CONTROL_MUTATIONS))
def test_verificador_exige_presupuesto_y_alarma(plan: dict, template: dict, mutation: str) -> None:
    broken = copy.deepcopy(plan | _controls_from(template))
    change, expected = CONTROL_MUTATIONS[mutation]
    change(broken)
    errors = fs9_cost_controls_errors(broken, template)
    assert any(expected in error for error in errors), errors


def test_plantilla_minima_no_desplegada(template: dict, inventory: dict) -> None:
    assert fs9_template_errors(template, inventory) == []
    assert "no desplegada" in template["Description"]
    types: dict[str, int] = {}
    for resource in template["Resources"].values():
        types[resource["Type"]] = types.get(resource["Type"], 0) + 1
    assert types == FS9_TEMPLATE_TYPES


def test_plantilla_lleva_la_politica_del_api_del_repo(template: dict) -> None:
    api = fs9_read_json(INFRA / "api-policy.json")
    worker = template["Resources"]["WorkerTaskRole"]["Properties"]["Policies"][0]["PolicyDocument"]
    assert fs9_template_file_errors(template, {"api": api, "worker": worker}) == []

    changed = copy.deepcopy(api)
    changed["Statement"][0]["Action"] = "s3:GetObject"
    errors = fs9_template_file_errors(template, {"api": changed, "worker": worker})
    assert errors == ["template.json: la política de ApiTaskRole no coincide con infra/api-policy.json"]


def _resource(template: dict, name: str) -> dict:
    return template["Resources"][name]["Properties"]


TEMPLATE_MUTATIONS: dict[str, tuple[Callable[[dict], object], str]] = {
    "con-base-de-datos": (
        lambda t: t["Resources"].update(Database={"Type": "AWS::RDS::DBInstance", "Properties": {}}),
        "fuera de la plantilla mínima",
    ),
    "con-red": (
        lambda t: t["Resources"].update(Network={"Type": "AWS::EC2::VPC", "Properties": {}}),
        "fuera de la plantilla mínima",
    ),
    "sin-rotulo": (lambda t: t.update(Description="Criba Intake en producción"), "no desplegada"),
    "con-outputs": (lambda t: t.update(Outputs={}), "sólo lleva"),
    "sin-cola-de-fallidos": (lambda t: _resource(t, "JobsQueue").pop("RedrivePolicy"), "RedrivePolicy"),
    "visibilidad-fuera-de-rango": (
        lambda t: _resource(t, "JobsQueue").update(VisibilityTimeout=50000),
        "43,200",
    ),
    "bucket-publico": (
        lambda t: _resource(t, "CvBucket")["PublicAccessBlockConfiguration"].update(BlockPublicPolicy=False),
        "acceso público",
    ),
    "politica-administrada": (
        lambda t: _resource(t, "WorkerTaskRole").update(ManagedPolicyArns=["arn:aws:iam::aws:policy/AdministratorAccess"]),
        "ManagedPolicyArns",
    ),
    "rol-de-ec2": (
        lambda t: _resource(t, "ApiTaskRole")["AssumeRolePolicyDocument"]["Statement"][0].update(
            Principal={"Service": "ec2.amazonaws.com"}
        ),
        "ecs-tasks",
    ),
    "comodin-en-plantilla": (
        lambda t: _resource(t, "WorkerTaskRole")["Policies"][0]["PolicyDocument"]["Statement"][1].update(Action="s3:*"),
        "comodín en acción",
    ),
    "presupuesto-filtrado-por-servicio": (
        lambda t: _resource(t, "MonthlyBudget")["Budget"].update(CostFilters={"Service": ["Amazon Bedrock"]}),
        "toda la cuenta",
    ),
    "alarma-en-otra-cola": (
        lambda t: _resource(t, "DeadLetterAlarm").update(Dimensions=[{"Name": "QueueName", "Value": "criba-intake-cvs"}]),
        "cola de fallidos",
    ),
}


@pytest.mark.parametrize("mutation", sorted(TEMPLATE_MUTATIONS))
def test_verificador_rechaza_plantillas_fuera_de_alcance(
    template: dict, inventory: dict, mutation: str
) -> None:
    broken = copy.deepcopy(template)
    change, expected = TEMPLATE_MUTATIONS[mutation]
    change(broken)
    errors = fs9_template_errors(broken, inventory)
    assert any(expected in error for error in errors), errors


def test_verificador_reporta_json_invalido_y_archivos_ausentes(tmp_path: Path) -> None:
    (tmp_path / "infra").mkdir()
    (tmp_path / "infra" / "access-inventory.json").write_text("{ no es json", encoding="utf-8")

    errors = fs9_errors(tmp_path)

    assert any("access-inventory.json: JSON inválido" in error for error in errors)
    assert "falta infra/cost-plan.json" in errors
    assert "falta infra/template.json" in errors

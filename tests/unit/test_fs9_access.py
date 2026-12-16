"""FS9: inventario observed/target y políticas mínimas, sin AWS ni red."""

from __future__ import annotations

import copy
from collections.abc import Callable
from pathlib import Path

import pytest

from scripts.check import (
    FS9_ACCOUNT,
    FS9_DLQ_ARN,
    FS9_MODEL_REGIONS,
    FS9_REGION,
    fs9_approved_pairs,
    fs9_inventory_errors,
    fs9_policy_errors,
    fs9_policy_pairs,
    fs9_read_json,
    fs9_target_resources,
)


ROOT = Path(__file__).resolve().parents[2]
INFRA = ROOT / "infra"


@pytest.fixture
def inventory() -> dict:
    return fs9_read_json(INFRA / "access-inventory.json")


def test_inventario_aprobado_es_valido(inventory: dict) -> None:
    assert fs9_inventory_errors(inventory, ROOT) == []
    assert set(inventory["processes"]) == {"api", "worker"}
    assert inventory["account"] == FS9_ACCOUNT
    assert inventory["region"] == FS9_REGION
    assert "ejemplo" in inventory["account_note"]


def test_observed_no_inventa_permisos_de_aws(inventory: dict) -> None:
    for process in inventory["processes"].values():
        assert process["aws_permissions_today"] == []
        assert all("action" not in item for item in process["observed"])
    sources = "\n".join(path.read_text(encoding="utf-8") for path in (ROOT / "src").rglob("*.py"))
    assert "boto3" not in sources
    assert "botocore" not in sources


def test_el_trabajador_de_fs8_no_lee_pdf_ni_secretos(inventory: dict) -> None:
    actors = (ROOT / "src" / "criba_intake" / "jobs" / "actors.py").read_text(encoding="utf-8")
    assert "get_pdf" not in actors and "read_bytes" not in actors
    assert "_FILE" not in actors and "sqlalchemy" not in actors
    assert "no lee el PDF" in inventory["processes"]["worker"]["not_observed"]


def _target(inventory: dict, process: str, action: str) -> dict:
    return next(item for item in inventory["processes"][process]["target"] if item["action"] == action)


def test_cada_proceso_lee_solo_sus_secretos_con_su_rol_de_tarea(inventory: dict) -> None:
    secrets = {
        name: {
            resource.rsplit(":", 1)[1]
            for item in process["target"]
            if item["action"] == "secretsmanager:GetSecretValue"
            for resource in fs9_target_resources(item)
        }
        for name, process in inventory["processes"].items()
    }
    assert secrets["api"] == {"criba-intake/db-??????", "criba-intake/jwt-??????"}
    assert secrets["worker"] == {"criba-intake/db-??????"}


def test_el_perfil_us_de_bedrock_cubre_el_modelo_en_cada_region(inventory: dict) -> None:
    invoke = _target(inventory, "worker", "bedrock:InvokeModel")
    profile, *models = fs9_target_resources(invoke)

    assert profile == "arn:aws:bedrock:us-east-1:111122223333:inference-profile/us.anthropic.claude-sonnet-5-5"
    assert models == [
        f"arn:aws:bedrock:{region}::foundation-model/anthropic.claude-sonnet-5-5"
        for region in FS9_MODEL_REGIONS
    ]
    assert "pending_validation" not in invoke
    assert "cada región" in invoke["reason"]


def test_el_webhook_firmado_no_pasa_al_objetivo(inventory: dict) -> None:
    worker = inventory["processes"]["worker"]
    webhook = next(item for item in worker["observed"] if item["touches"] == "webhook opcional")
    assert webhook["in_target"] is False
    assert all("webhook" not in item["reason"].lower() for item in worker["target"])


def test_cada_permiso_objetivo_tiene_razon_y_leccion(inventory: dict) -> None:
    for process in inventory["processes"].values():
        for item in process["target"]:
            assert item["reason"].endswith(".")
            assert item["lesson"].startswith(("aws-1-", "aws-2-"))
            for resource in fs9_target_resources(item):
                assert ":111122223333:" in resource or resource.startswith(
                    ("arn:aws:s3:::", "arn:aws:bedrock:")
                )


def _replace_resource(inventory: dict, process: str, action: str, index: int, resource: str) -> None:
    item = _target(inventory, process, action)
    resources = list(fs9_target_resources(item))
    resources[index] = resource
    item["resource"] = resources if len(resources) > 1 else resource


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (lambda inv: inv["processes"]["worker"]["observed"].append({"action": "s3:GetObject"}), "observed no puede"),
        (lambda inv: inv["processes"]["api"]["observed"].append({"does": "usa sqs:SendMessage"}), "observed no puede"),
        (lambda inv: inv["processes"]["worker"]["aws_permissions_today"].append("s3:GetObject"), "aws_permissions_today"),
        (lambda inv: inv["processes"]["worker"]["target"][0].update(lesson="fs5-1-1"), "lección"),
        (lambda inv: inv["processes"]["worker"]["target"][0].update(reason="Recibe. Y borra."), "una frase"),
        (lambda inv: inv["processes"]["worker"]["target"][0].update(action="sqs:*"), "comodín"),
        (
            lambda inv: inv["processes"]["api"]["target"][1].update(
                resource="arn:aws:sqs:us-west-2:444455556666:criba-intake-cvs"
            ),
            "cuenta de ejemplo",
        ),
        (lambda inv: inv.update(account_note="Cuenta de producción."), "de ejemplo"),
        (lambda inv: inv["processes"].pop("worker"), "api y worker"),
        (
            lambda inv: _replace_resource(
                inv, "worker", "secretsmanager:GetSecretValue", 0,
                "arn:aws:secretsmanager:us-east-1:111122223333:secret:criba-intake/db-*",
            ),
            "-??????",
        ),
        (
            lambda inv: _replace_resource(
                inv, "worker", "bedrock:InvokeModel", 2,
                "arn:aws:bedrock:us-east-2:111122223333:foundation-model/anthropic.claude-sonnet-5-5",
            ),
            "cuenta vacía",
        ),
        (
            lambda inv: _replace_resource(
                inv, "worker", "bedrock:InvokeModel", 3,
                "arn:aws:bedrock:eu-west-1::foundation-model/anthropic.claude-sonnet-5-5",
            ),
            "región del perfil US",
        ),
        (lambda inv: _target(inv, "worker", "bedrock:InvokeModel").update(resource=[]), "al menos un recurso"),
    ],
    ids=[
        "permiso-en-observed",
        "accion-en-texto-observed",
        "aws-hoy",
        "leccion-desconocida",
        "razon-de-dos-frases",
        "comodin-en-inventario",
        "otra-cuenta-y-region",
        "cuenta-no-rotulada",
        "proceso-ausente",
        "secreto-con-asterisco",
        "modelo-con-cuenta",
        "modelo-fuera-del-perfil",
        "permiso-sin-recurso",
    ],
)
def test_inventario_rechaza_afirmaciones_falsas(
    inventory: dict, change: Callable[[dict], object], expected: str
) -> None:
    broken = copy.deepcopy(inventory)
    change(broken)
    errors = fs9_inventory_errors(broken, ROOT)
    assert any(expected in error for error in errors), errors


def test_politica_del_api_es_exactamente_la_aprobada(inventory: dict) -> None:
    policy = fs9_read_json(INFRA / "api-policy.json")
    approved = fs9_approved_pairs(inventory, "api")

    assert fs9_policy_errors(policy, approved, "api-policy.json") == []
    assert fs9_policy_pairs(policy) == approved
    assert all(action.split(":")[0] != "bedrock" for action, _ in approved)


def _policy_from(pairs: set[tuple[str, str]]) -> dict:
    return {
        "Version": "2012-10-17",
        "Statement": [
            {"Effect": "Allow", "Action": action, "Resource": resource}
            for action, resource in sorted(pairs)
        ],
    }


def _statement(policy: dict, action: str) -> dict:
    return next(statement for statement in policy["Statement"] if statement["Action"] == action)


POLICY_MUTATIONS: dict[str, tuple[Callable[[dict], None], str]] = {
    "accion-comodin": (lambda p: _statement(p, "sqs:ReceiveMessage").update(Action="*"), "comodín en acción"),
    "servicio-comodin": (lambda p: _statement(p, "s3:GetObject").update(Action="s3:*"), "comodín en acción"),
    "recurso-comodin": (lambda p: _statement(p, "s3:GetObject").update(Resource="*"), "comodín en recurso"),
    "accion-adicional": (
        lambda p: p["Statement"].append(
            {"Effect": "Allow", "Action": "s3:DeleteObject", "Resource": _statement(p, "s3:GetObject")["Resource"]}
        ),
        "acción de más",
    ),
    "recurso-adicional": (
        lambda p: _statement(p, "sqs:ReceiveMessage").update(
            Resource=[_statement(p, "sqs:ReceiveMessage")["Resource"], FS9_DLQ_ARN]
        ),
        "recurso de más",
    ),
    "permiso-ausente": (lambda p: p["Statement"].remove(_statement(p, "sqs:DeleteMessage")), "falta permiso necesario"),
    "recurso-incorrecto": (
        lambda p: _statement(p, "s3:GetObject").update(
            Resource=_statement(p, "s3:GetObject")["Resource"].split("/", 1)[0]
        ),
        "acción correcta sobre recurso incorrecto",
    ),
    "secreto-ausente": (
        lambda p: p["Statement"].remove(_statement(p, "secretsmanager:GetSecretValue")),
        "falta permiso necesario",
    ),
    "secreto-de-sesiones": (
        lambda p: _statement(p, "secretsmanager:GetSecretValue").update(
            Resource="arn:aws:secretsmanager:us-east-1:111122223333:secret:criba-intake/jwt-??????"
        ),
        "acción correcta sobre recurso incorrecto",
    ),
    "perfil-sin-modelo-regional": (
        lambda p: p["Statement"].remove(
            next(s for s in p["Statement"] if "us-west-2::foundation-model" in s["Resource"])
        ),
        "falta permiso necesario",
    ),
    "deny": (lambda p: _statement(p, "s3:GetObject").update(Effect="Deny"), "no es Allow"),
    "condicion": (lambda p: _statement(p, "s3:GetObject").update(Condition={}), "sólo se aceptan"),
    "version-antigua": (lambda p: p.update(Version="2008-10-17"), "Version"),
}


@pytest.mark.parametrize("mutation", sorted(POLICY_MUTATIONS))
def test_verificador_rechaza_politicas_del_trabajador_rotas(inventory: dict, mutation: str) -> None:
    approved = fs9_approved_pairs(inventory, "worker")
    policy = _policy_from(approved)
    assert fs9_policy_errors(policy, approved, "worker-policy.json") == []

    change, expected = POLICY_MUTATIONS[mutation]
    change(policy)
    errors = fs9_policy_errors(policy, approved, "worker-policy.json")

    assert any(expected in error for error in errors), errors

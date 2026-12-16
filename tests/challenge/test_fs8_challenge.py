import pytest

from scripts.generate_fs8_raw import build_records
from criba_intake.data_pipeline.rules import (
    CHALLENGE_RULES,
    evaluate_records,
    failed_rule,
)


pytestmark = [pytest.mark.challenge, pytest.mark.fs8_challenge]


def test_correo_invalido_va_a_cuarentena_con_linaje() -> None:
    source = dict(build_records()[0], email="correo-invalido")
    result = evaluate_records([source], rules=CHALLENGE_RULES)

    assert result["silver"] == []
    assert len(result["quarantine"]) == 1
    assert result["quarantine"][0]["rule_id"] == "email_valid"
    assert result["quarantine"][0]["source_ref"] == source["source_ref"]


def test_example_com_es_valido_y_conserva_conteo() -> None:
    source = dict(build_records()[0], email="reto@example.com")
    result = evaluate_records([source], rules=CHALLENGE_RULES)

    assert len(result["silver"]) == 1
    assert result["quarantine"] == []
    assert result["silver"][0]["record_id"] == source["record_id"]
    assert failed_rule(source, rules=CHALLENGE_RULES) is None
    assert any(rule.rule_id == "email_valid" for rule in CHALLENGE_RULES)

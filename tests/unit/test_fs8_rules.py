from scripts.generate_fs8_raw import build_records
from criba_intake.data_pipeline.rules import EMAIL_RULE, evaluate_records, failed_rule


def test_fixture_fija_reconciliacion_24_18_4_2() -> None:
    records = build_records()
    result = evaluate_records(records)

    assert len(records) == 24
    assert len(result["silver"]) == 18
    assert len(result["quarantine"]) == 4
    assert len(result["duplicates"]) == 2
    assert 24 == 18 + 4 + 2


def test_reglas_exponen_identificador_y_predicado() -> None:
    invalid = dict(build_records()[0], email="no-es-correo")
    valid = dict(build_records()[0], email="persona@example.com")

    assert EMAIL_RULE.rule_id == "email_valid"
    assert failed_rule(invalid).rule_id == "email_valid"
    assert failed_rule(valid) is None

def test_prepared_contract_failure() -> None:
    actual_status = 404
    expected_status = 200
    assert actual_status == expected_status, "fallo preparado: el contrato detecta el estado incorrecto"

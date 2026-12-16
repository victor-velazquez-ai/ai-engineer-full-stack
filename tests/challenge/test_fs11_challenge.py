import pytest


@pytest.mark.challenge
@pytest.mark.fs11_challenge
def test_tenant_and_write_scope_fail_closed() -> None:
    pytest.skip("RETO FS11: prueba 404 entre tenants y 403 para solo_lectura")

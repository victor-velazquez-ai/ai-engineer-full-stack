from __future__ import annotations

import pytest


pytestmark = [pytest.mark.challenge, pytest.mark.fs10_challenge]


def test_recorded_extraction_challenge() -> None:
    pytest.fail(
        "Reto FS10: prueba Diana, la respuesta estructurada y una sola llamada al proveedor",
        pytrace=False,
    )


def test_invalid_json_challenge() -> None:
    pytest.fail(
        "Reto FS10: selecciona invalid-json.txt y exige 502 provider_error sanitizado",
        pytrace=False,
    )

import pytest


pytestmark = pytest.mark.challenge


def test_meridian_lists_only_its_candidates(client, sofia_auth) -> None:
    response = client.get("/vacantes/vac-meridian-ops-001/candidatos", auth=sofia_auth)
    assert response.status_code == 200
    assert [candidate["full_name"] for candidate in response.json()] == ["Diana Ortiz", "Maya Chen"]
    assert {candidate["vacante_id"] for candidate in response.json()} == {"vac-meridian-ops-001"}


def test_northstar_cannot_see_meridian_vacancy(client, marcus_auth) -> None:
    response = client.get("/vacantes/vac-meridian-ops-001/candidatos", auth=marcus_auth)
    assert response.status_code == 404
    assert response.json()["code"] == "not_found"


def test_vacancy_path_is_validated(client, sofia_auth) -> None:
    response = client.get("/vacantes/INVALID/candidatos", auth=sofia_auth)
    assert response.status_code == 422

import pytest


@pytest.mark.challenge
@pytest.mark.fs11_challenge
def test_tenant_and_write_scope_fail_closed(
    client, sofia_auth, marcus_auth, read_only_auth
) -> None:
    visible = client.get(
        "/vacantes/vac-meridian-ops-001/candidatos", auth=sofia_auth
    )
    hidden = client.request(
        "GET",
        "/vacantes/vac-meridian-ops-001/candidatos",
        auth=marcus_auth,
        json={"tenant_id": "meridian-logistics"},
    )
    corrected = client.patch(
        "/panel/extracciones/ext-cv-meridian-diana/campos/current_title",
        auth=sofia_auth,
        json={"value": "Lead de operaciones"},
    )
    denied = client.patch(
        "/panel/extracciones/ext-cv-meridian-diana/campos/current_title",
        auth=read_only_auth,
        json={"value": "No debe guardarse"},
    )

    assert visible.status_code == 200
    assert {item["full_name"] for item in visible.json()} == {"Diana Ortiz", "Maya Chen"}
    assert hidden.status_code == 404
    assert corrected.status_code == 200
    assert corrected.json()["current_title"] == "Lead de operaciones"
    assert denied.status_code == 403

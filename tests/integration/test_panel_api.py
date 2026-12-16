def test_panel_read_model_is_scoped_and_has_synthetic_evidence(client, sofia_auth) -> None:
    response = client.get("/panel/postulaciones", auth=sofia_auth)

    assert response.status_code == 200
    assert [item["candidate"]["full_name"] for item in response.json()] == [
        "Diana Ortiz",
        "Maya Chen",
    ]
    diana = response.json()[0]
    assert diana["extraction"]["evidence"]["current_title"] == {
        "fragment": "Operations Analyst",
        "filename": "cv-sintetico-diana-ortiz.pdf",
        "label": "CV sintético",
    }


def test_panel_read_model_never_accepts_tenant_filter(client, sofia_auth) -> None:
    response = client.get(
        "/panel/postulaciones?tenant_id=northstar-health", auth=sofia_auth
    )
    assert response.status_code == 200
    assert {item["candidate"]["full_name"] for item in response.json()} == {
        "Diana Ortiz",
        "Maya Chen",
    }


def test_field_correction_persists_in_effective_profile(client, sofia_auth) -> None:
    corrected = client.patch(
        "/panel/extracciones/ext-cv-meridian-diana/campos/current_title",
        auth=sofia_auth,
        json={"value": "Senior Operations Analyst"},
    )
    assert corrected.status_code == 200
    assert corrected.json()["current_title"] == "Senior Operations Analyst"

    reloaded = client.get("/panel/postulaciones", auth=sofia_auth)
    assert reloaded.json()[0]["extraction"]["profile"]["current_title"] == (
        "Senior Operations Analyst"
    )


def test_foreign_field_correction_is_404(client, marcus_auth) -> None:
    response = client.patch(
        "/panel/extracciones/ext-cv-meridian-diana/campos/current_title",
        auth=marcus_auth,
        json={"value": "No debe guardarse"},
    )
    assert response.status_code == 404


def test_field_correction_validates_runtime_type(client, sofia_auth) -> None:
    response = client.patch(
        "/panel/extracciones/ext-cv-meridian-diana/campos/years_experience",
        auth=sofia_auth,
        json={"value": "cinco"},
    )
    assert response.status_code == 422


def test_cors_preflight_is_explicit(client) -> None:
    response = client.options(
        "/panel/postulaciones",
        headers={
            "Origin": "http://127.0.0.1:3000",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "authorization",
        },
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://127.0.0.1:3000"
    assert "GET" in response.headers["access-control-allow-methods"]
    assert "authorization" in response.headers["access-control-allow-headers"].lower()

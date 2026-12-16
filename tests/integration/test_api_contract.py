from pathlib import Path


def test_health_is_public(client) -> None:
    response = client.get("/health", headers={"X-Request-ID": "test-health"})
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "model_mode": "fake"}
    assert response.headers["x-request-id"] == "test-health"


def test_missing_credentials_is_401(client) -> None:
    response = client.get("/cvs/cv-meridian-diana", headers={"X-Request-ID": "test-401"})
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert response.json()["code"] == "authentication_required"


def test_upload_synthetic_pdf_is_201(client, sofia_auth) -> None:
    pdf_path = Path(__file__).resolve().parents[2] / "data" / "fs1" / "cv-sintetico-diana-ortiz.pdf"
    response = client.post(
        "/cvs",
        auth=sofia_auth,
        data={"vacante_id": "vac-meridian-ops-001"},
        files={"file": (pdf_path.name, pdf_path.read_bytes(), "application/pdf")},
    )
    assert response.status_code == 201
    assert response.json()["tenant_id"] == "meridian-logistics"
    assert response.json()["filename"] == "cv-sintetico-diana-ortiz.pdf"


def test_invalid_vacancy_is_422_before_handler(client, sofia_auth) -> None:
    response = client.post(
        "/cvs",
        auth=sofia_auth,
        data={"vacante_id": "INVALID"},
        files={"file": ("cv.pdf", b"%PDF-1.4\n", "application/pdf")},
    )
    assert response.status_code == 422
    assert response.json()["code"] == "validation_error"


def test_wrong_media_type_is_415(client, sofia_auth) -> None:
    response = client.post(
        "/cvs",
        auth=sofia_auth,
        data={"vacante_id": "vac-meridian-ops-001"},
        files={"file": ("cv.txt", b"not-a-pdf", "text/plain")},
    )
    assert response.status_code == 415


def test_other_tenant_gets_same_404_as_missing(client, marcus_auth) -> None:
    foreign = client.get("/cvs/cv-meridian-diana", auth=marcus_auth)
    missing = client.get("/cvs/cv-does-not-exist", auth=marcus_auth)
    assert foreign.status_code == missing.status_code == 404
    assert foreign.json()["message"] == missing.json()["message"]


def test_fake_extraction_is_structured(client, sofia_auth) -> None:
    response = client.post("/cvs/cv-meridian-diana/extracciones", auth=sofia_auth)
    assert response.status_code == 201
    body = response.json()
    assert body["provider"] == "fake"
    assert body["model"] == "fake-sha256-v1"
    assert body["profile"]["full_name"] == "Diana Ortiz"


def test_native_sse_has_meta_deltas_and_done(client, sofia_auth) -> None:
    assert client.post("/cvs/cv-meridian-diana/extracciones", auth=sofia_auth).status_code == 201
    response = client.get("/cvs/cv-meridian-diana/resumen/stream", auth=sofia_auth)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert "event: meta" in response.text
    assert response.text.count("event: delta") == 3
    assert "event: done" in response.text

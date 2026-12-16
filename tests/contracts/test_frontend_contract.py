from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from criba_intake.domain.models import PanelApplicationRead
from criba_intake.main import app


CONTRACT_PATH = Path(__file__).with_name("frontend-uses.json")


def _deref(schema: dict[str, Any], root: dict[str, Any]) -> dict[str, Any]:
    while "$ref" in schema:
        target: Any = root
        for part in schema["$ref"].removeprefix("#/").split("/"):
            target = target[part]
        schema = target
    return schema


def _without_null(schema: dict[str, Any], root: dict[str, Any]) -> dict[str, Any]:
    schema = _deref(schema, root)
    variants = schema.get("anyOf", schema.get("oneOf"))
    if variants:
        non_null = [item for item in variants if item.get("type") != "null"]
        if len(non_null) == 1:
            return _deref(non_null[0], root)
    return schema


def _schema_at(root: dict[str, Any], path: str) -> dict[str, Any]:
    current = root
    for part in path.split("."):
        current = _without_null(current, root)
        if current.get("type") == "array":
            current = current["items"]
            current = _without_null(current, root)
        if part == "*":
            current = current["additionalProperties"]
        else:
            current = current["properties"][part]
    return _deref(current, root)


def _schema_type(schema: dict[str, Any], root: dict[str, Any]) -> str:
    schema = _deref(schema, root)
    variants = schema.get("anyOf", schema.get("oneOf"))
    if variants:
        types = [_schema_type(item, root) for item in variants]
        return "|".join(sorted(types, key=lambda item: item == "null"))
    if "type" in schema:
        return schema["type"]
    if "properties" in schema or "additionalProperties" in schema:
        return "object"
    raise AssertionError(f"Schema sin tipo: {schema}")


def _value_at(document: Any, path: str) -> Any:
    current = document
    for part in path.split("."):
        if current is None:
            return None
        current = next(iter(current.values())) if part == "*" else current[part]
    return current


def _value_type(value: Any) -> str:
    if value is None:
        return "null"
    if type(value) is int:
        return "integer"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return type(value).__name__


def test_frontend_manifest_matches_pydantic_openapi_and_response(
    client: TestClient, sofia_auth: tuple[str, str]
) -> None:
    manifest = json.loads(CONTRACT_PATH.read_text(encoding="utf-8"))
    pydantic_schema = PanelApplicationRead.model_json_schema()
    openapi = app.openapi()
    response_schema = openapi["paths"][manifest["endpoint"]]["get"]["responses"]["200"][
        "content"
    ]["application/json"]["schema"]["items"]
    openapi_root = {
        **openapi,
        "properties": _deref(response_schema, openapi).get("properties", {}),
    }

    for path, expected_type in manifest["fields"].items():
        try:
            pydantic_type = _schema_type(_schema_at(pydantic_schema, path), pydantic_schema)
            openapi_type = _schema_type(_schema_at(openapi_root, path), openapi_root)
        except KeyError:
            pytest.fail(f"El backend ya no expone {path}", pytrace=False)
        assert pydantic_type == expected_type, f"Pydantic cambió {path}"
        assert openapi_type == expected_type, f"OpenAPI cambió {path}"

    response = client.get(manifest["endpoint"], auth=sofia_auth)
    assert response.status_code == 200
    document = response.json()[0]
    for path, expected_type in manifest["fields"].items():
        assert _value_type(_value_at(document, path)) in expected_type.split("|"), (
            f"La respuesta cambió {path}"
        )

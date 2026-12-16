from pathlib import Path

import pytest
import yaml


pytestmark = [pytest.mark.challenge, pytest.mark.fs6_challenge]


ROOT = Path(__file__).resolve().parents[2]


def test_frontend_del_perfil_reto_cumple_el_contrato() -> None:
    compose = yaml.safe_load((ROOT / "compose.yaml").read_text(encoding="utf-8"))
    frontend = compose["services"]["frontend"]
    assert frontend["profiles"] == ["reto"]
    assert frontend["build"] == {"context": "./frontend", "dockerfile": "Dockerfile"}
    assert frontend["image"] == "criba-frontend:fs6"
    assert frontend["ports"] == ["127.0.0.1:3000:3000"]
    assert frontend["healthcheck"]["test"][:3] == ["CMD", "node", "-e"]
    assert frontend["depends_on"]["api"]["condition"] == "service_healthy"
    assert frontend["deploy"]["resources"]["limits"]["memory"] == "256M"

    dockerfile = (ROOT / "frontend" / "Dockerfile").read_text(encoding="utf-8")
    node_image = "node:24-bookworm-slim@sha256:115c0283a4266dd3efe6c0cd3841738842d8fd66fb8b4fd2eebbaee2ff7d27b8"
    real_build = dockerfile.count(f"FROM {node_image}") >= 2 and "npm ci" in dockerfile and "npm run build" in dockerfile
    host_contingency = "contingencia" in dockerfile.lower() and "COPY .next/standalone" in dockerfile
    assert real_build or host_contingency
    assert "NODE_OPTIONS=--max-old-space-size=640" in dockerfile or host_contingency
    assert "USER node" in dockerfile
    assert "HEALTHCHECK" in dockerfile
    assert 'CMD ["node", "server.js"]' in dockerfile

    next_config = (ROOT / "frontend" / "next.config.ts").read_text(encoding="utf-8")
    assert 'output: "standalone"' in next_config

from __future__ import annotations

import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
CAPTURE = (ROOT / "scripts" / "fs6-capture.ps1").read_text(encoding="utf-8")
MAKEFILE = (ROOT / "Makefile").read_text(encoding="utf-8")


def test_makefile_genera_secreto_y_construye_secuencialmente() -> None:
    assert "docker-secret:" in MAKEFILE
    assert "secrets.token_urlsafe" in MAKEFILE
    assert "docker compose build api" in MAKEFILE
    assert "docker compose up -d --wait --no-build" in MAKEFILE
    down = MAKEFILE.split("docker-down:", maxsplit=1)[1]
    assert "docker compose down" in down
    assert " -v" not in down and "--volumes" not in down


def test_capturador_usa_ruta_neutral_proyecto_y_limites_ram() -> None:
    assert '$neutralRoot = "C:\\curso-dk\\repo"' in CAPTURE
    assert '$env:COMPOSE_PROJECT_NAME = "criba"' in CAPTURE
    assert "$initialRam -ge 84.0" in CAPTURE
    assert "$ram -ge 86.0" in CAPTURE
    assert "$frontendRam -ge 70.0" in CAPTURE
    assert "Assert-ContainerOwnership \"criba-pg\"" in CAPTURE
    assert "Assert-ContainerOwnership \"criba-redis\"" in CAPTURE
    assert "finally {" in CAPTURE
    assert '"compose", "--profile", "reto", "down"' in CAPTURE
    assert "--volumes" not in CAPTURE
    assert "Initialize-NeutralClone" in CAPTURE
    assert 'Invoke-WatchedCommand "git" @("clone", "--quiet", "--no-hardlinks", $sourceRoot' not in CAPTURE
    assert "Remove-PrivatePaths" in CAPTURE


def test_capturador_emite_paquete_y_simula_registro_sin_contactarlo() -> None:
    for name in (
        "command.txt",
        "stdout.txt",
        "stderr.txt",
        "versions.json",
        "manifest.json",
        "run.json",
    ):
        assert name in CAPTURE
    assert '"SIMULACIÓN"' in CAPTURE
    assert '"image", "tag"' in CAPTURE
    assert "registry.example.invalid/criba/api:fs6" in CAPTURE
    assert not re.search(r'docker(?:\s+image)?\s+push', CAPTURE, re.IGNORECASE)


def test_cambio_de_cache_ocurre_en_copia_desechable() -> None:
    assert '$mutationRoot = "C:\\curso-dk\\fs6-build-cache-copy"' in CAPTURE
    assert "Add-Content -Path (Join-Path $mutationRoot" in CAPTURE
    assert "Add-Content -Path (Join-Path $neutralRoot" not in CAPTURE

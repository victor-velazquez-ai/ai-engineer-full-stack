from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def test_capturador_es_utf8_bom_y_compatible_con_rutas_absolutas() -> None:
    path = ROOT / "scripts" / "fs8-capture.ps1"
    raw = path.read_bytes()
    source = raw.decode("utf-8-sig")

    assert raw.startswith(b"\xef\xbb\xbf")
    assert "[IO.Path]::IsPathRooted($Out)" in source
    assert '[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)' in source
    assert '$env:PYTHONIOENCODING = "utf-8"' in source
    assert '$ErrorActionPreference = "Continue"' in source
    assert "{{json .Client.Version}}" in source
    assert "ConvertFrom-Json" in source
    assert "} finally {" in source


def test_capturador_acota_docker_ram_red_y_salidas() -> None:
    source = (ROOT / "scripts" / "fs8-capture.ps1").read_text(encoding="utf-8-sig")

    for scenario in (
        "inventory",
        "bronze",
        "silver",
        "gold",
        "incremental",
        "orchestrate",
        "challenge",
    ):
        assert f'"{scenario}"' in source
    for argument in ("--network", "none", "--memory=2g", "--cpus=2", "--rm"):
        assert f'"{argument}"' in source
    assert "-ge 84.0" in source
    assert "-ge 86.0" in source
    for output in (
        "command.txt",
        "stdout.txt",
        "stderr.txt",
        "versions.json",
        "run.json",
        "ram-samples.json",
        "manifest.json",
    ):
        assert output in source


def test_imagen_de_datos_usa_base_uv_y_lock_fijados() -> None:
    source = (ROOT / "docker" / "fs8-data.Dockerfile").read_text(encoding="utf-8")

    assert "python:3.12-slim@sha256:5b5fe805" in source
    assert "ghcr.io/astral-sh/uv:0.13.16@sha256:492bbd8" in source
    assert source.count("uv sync --frozen") == 2
    assert "--no-dev" not in source
    assert "pip install" not in source

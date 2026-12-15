from __future__ import annotations

from criba_intake.core import config


def test_settings_read_openai_key_from_repo_env(monkeypatch, tmp_path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("OPENAI_API_KEY=from-repo-env\n", encoding="utf-8")
    monkeypatch.setattr(config, "REPO_ENV_FILE", env_file)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    settings = config.Settings.from_env()

    assert settings.openai_api_key() == "from-repo-env"


def test_environment_key_overrides_repo_env(monkeypatch, tmp_path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("OPENAI_API_KEY=from-repo-env\n", encoding="utf-8")
    monkeypatch.setattr(config, "REPO_ENV_FILE", env_file)
    monkeypatch.setenv("OPENAI_API_KEY", "from-process-environment")

    settings = config.Settings.from_env()

    assert settings.openai_api_key() == "from-process-environment"

from __future__ import annotations

from criba_intake.core import config


MODEL_KEY_ENV = "OPENAI_" + "API_KEY"


def test_settings_read_openai_key_from_repo_env(monkeypatch, tmp_path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(f"{MODEL_KEY_ENV}=from-repo-env\n", encoding="utf-8")
    monkeypatch.setattr(config, "REPO_ENV_FILE", env_file)
    monkeypatch.delenv(MODEL_KEY_ENV, raising=False)

    settings = config.Settings.from_env()

    assert settings.model_api_key() == "from-repo-env"


def test_environment_key_overrides_repo_env(monkeypatch, tmp_path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(f"{MODEL_KEY_ENV}=from-repo-env\n", encoding="utf-8")
    monkeypatch.setattr(config, "REPO_ENV_FILE", env_file)
    monkeypatch.setenv(MODEL_KEY_ENV, "from-process-environment")

    settings = config.Settings.from_env()

    assert settings.model_api_key() == "from-process-environment"

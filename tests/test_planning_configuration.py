"""Provider configuration, exercised with fake credentials and provider I/O."""

from types import SimpleNamespace

import pytest

from planning.config import DEFAULT_MODEL, create_model
from planning.store import Store


@pytest.mark.parametrize("effort", ["low", "medium"])
def test_sol_uses_explicit_live_choice_and_configured_rates(tmp_path, monkeypatch, effort):
    """Use the configured OpenAI endpoint, rates and reasoning effort."""
    store = Store(tmp_path / "runtime/planning.sqlite3")
    marker = tmp_path / ".PAID_RUNS_DISABLED"
    marker.write_text("Offline unless --live was requested")
    monkeypatch.setenv("OPENAI_API_KEY", "fixture-key-not-real")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://invalid.example")
    seen = []

    def fake_client(**kwargs):
        seen.append(kwargs)
        return SimpleNamespace()

    monkeypatch.setattr("planning.config.AsyncOpenAI", fake_client)
    model = create_model(tmp_path, store, "gpt-6.2-sol", live=True, reasoning_effort=effort)
    assert model.reasoning_effort == effort
    assert model.max_output_tokens == 128000
    assert float(model.prices["prompt"]) == 2e-6
    assert float(model.prices["completion"]) == 1e-5
    assert float(model.prices["input_cache_read"]) == 1e-7
    assert model.prices["long_context_threshold"] == 272000
    assert seen == [{
        "api_key": "fixture-key-not-real",
        "base_url": "https://api.openai.com/v1",
        "timeout": None,
        "max_retries": 0,
    }]
    assert marker.exists()
    assert not list(store.path.parent.glob("budget*.json"))


def test_live_opt_in_precedes_credentials_and_network(tmp_path, monkeypatch):
    """Block both providers before reading keys or constructing live clients."""
    def forbidden(*args, **kwargs):
        pytest.fail("Offline execution reached credential or network access")

    monkeypatch.setattr("planning.config.dotenv_values", forbidden)
    monkeypatch.setattr("planning.config.requests.get", forbidden)
    monkeypatch.setattr("planning.config.AsyncOpenAI", forbidden)
    for model in ("gpt-6.2-sol", "openai/gpt-6.2-sol"):
        with pytest.raises(RuntimeError, match="requires --live"):
            create_model(tmp_path, None, model)


def test_openrouter_uses_only_project_key(tmp_path, monkeypatch):
    """OpenRouter access uses only the project credential."""
    captured = []
    monkeypatch.setenv("OPENROUTER_API_KEY", "ambient-personal-fixture")
    monkeypatch.setenv("OPENAI_API_KEY", "ambient-openai-fixture")
    monkeypatch.setattr(
        "planning.config.dotenv_values",
        lambda path, **kwargs: {"OPENROUTER_API_KEY": "project-fixture"},
    )

    def get(url, **kwargs):
        assert url.endswith("/models")
        data = [{
            "id": DEFAULT_MODEL,
            "supported_parameters": ["tools", "structured_outputs"],
            "context_length": 1000000,
            "top_provider": {"max_completion_tokens": 128000},
            "pricing": {"prompt": "0.0000001", "completion": "0.0000001"},
        }]
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: {"data": data})

    monkeypatch.setattr("planning.config.requests.get", get)

    def client(**kwargs):
        captured.append(kwargs["api_key"])
        return SimpleNamespace()

    monkeypatch.setattr("planning.config.AsyncOpenAI", client)
    create_model(
        tmp_path,
        Store(tmp_path / "db"),
        DEFAULT_MODEL,
        live=True,
    )
    assert captured == ["project-fixture"]

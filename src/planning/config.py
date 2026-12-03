"""Explicit model and pricing configuration."""

import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import requests
from dotenv import dotenv_values
from openai import AsyncOpenAI

from planning.llm import Model, RunLimits
from planning.store import Store

DEFAULT_MODEL = "openai/gpt-6.2-sol"


@contextmanager
def isolated_provider_environment() -> Iterator[None]:
    """Use only the auth and endpoint passed to the SDK."""
    saved = {k: os.environ.pop(k) for k in list(os.environ) if k.startswith("OPENAI_")}
    try:
        yield
    finally:
        os.environ.update(saved)


def create_model(
    root: Path,
    store: Store,
    model_id: str = DEFAULT_MODEL,
    *,
    live: bool = False,
    reasoning_effort: str = "low",
    limits: RunLimits | None = None,
) -> Model:
    """Read provider credentials only after an explicit live invocation."""
    if not live:
        raise RuntimeError("Live model access requires --live")
    cap = limits or RunLimits()
    cap.check()
    direct = model_id == "gpt-6.2-sol"
    metadata: dict[str, Any]
    if direct:
        key = os.environ.get("OPENAI_API_KEY")
        if not key:
            raise ValueError("Direct OpenAI requires OPENAI_API_KEY")
        base_url = "https://api.openai.com/v1"
        # Standard API rates from the official gpt-6.2-sol model page, 20 Nov 2026.
        metadata = {
            "id": model_id,
            "context_length": 1000000,
            "top_provider": {"max_completion_tokens": 128000},
            "pricing": {
                "prompt": "0.000002",
                "completion": "0.00001",
                "input_cache_read": "0.0000001",
                "input_cache_write": "0.0000025",
                "input_cache_write_12h": "0.000005",
                "provider": "openai",
                "long_context_threshold": 272000,
                "long_input_multiplier": 2,
                "long_output_multiplier": 1.5,
                "source": "https://developers.openai.com/api/docs/models/gpt-6.2-sol",
            },
        }
    else:
        values = dotenv_values(root / ".env", interpolate=False)
        key = values.get("OPENROUTER_API_KEY")
        base_url = values.get("OPENROUTER_BASE_URL") or "https://openrouter.ai/api/v1"
        if not key:
            raise ValueError("Run uv run --locked assignment-setup before live model calls")
        response = requests.get("https://openrouter.ai/api/v1/models", timeout=cap.remaining_seconds())
        response.raise_for_status()
        entry = next(
            (item for item in response.json()["data"] if item["id"] == model_id), None
        )
        if entry is None:
            raise ValueError(f"Model {model_id} is absent from the provider catalogue")
        metadata = entry
        required = {"tools", "structured_outputs"}
        if not required <= set(metadata.get("supported_parameters", [])):
            raise ValueError("The configured model must support tools and structured output")
    cap.check()
    output_limit = metadata.get("top_provider", {}).get("max_completion_tokens") or metadata["context_length"]
    prices = dict(metadata["pricing"])
    if model_id == DEFAULT_MODEL:
        prices.update(long_context_threshold=272000, long_input_multiplier=2, long_output_multiplier=1.5)
    # Each charged attempt is visible in the local trace.
    with isolated_provider_environment():
        client = AsyncOpenAI(api_key=key, base_url=base_url, timeout=None, max_retries=0)
    store.cache("model-metadata:" + model_id, metadata)
    return Model(client, model_id, prices, store, max_output_tokens=output_limit, reasoning_effort=reasoning_effort)

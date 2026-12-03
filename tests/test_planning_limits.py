"""Case spending and the deadline apply at the request boundary."""

import time

import pytest

from planning import llm


def test_case_defaults_and_ceiling():
    """Use five dollars and ten minutes for a case."""
    cap = llm.RunLimits()
    assert cap.budget_usd == 5
    assert cap.deadline_seconds == 600
    with pytest.raises(ValueError):
        llm.RunLimits(budget_usd=5.01)
    with pytest.raises(ValueError):
        llm.RunLimits(deadline_seconds=601)


def test_admission_reserves_inflight_exposure():
    """Do not spend the same dollars on overlapping requests."""
    cap = llm.RunLimits(budget_usd=1)
    cap.reserve(6, 6, 0.6)
    with pytest.raises(llm.BudgetExceededError):
        cap.reserve(6, 6, 0.6)


def test_unknown_failures_keep_cost_and_token_exposure():
    """Retain the reservation when the final charge is unknown."""
    cap = llm.RunLimits(budget_usd=0.2)
    ticket = cap.reserve(100, 50, 0.15)
    cap.settle(ticket)
    assert cap.metrics()["cost_usd"] == pytest.approx(0.15)
    assert cap.metrics()["input_tokens"] == 100
    with pytest.raises(llm.BudgetExceededError):
        cap.reserve(1, 1, 0.1)


def test_tokens_are_measured_without_a_case_cap():
    """Record token and request counts without stopping a funded case."""
    cap = llm.RunLimits()
    for _ in range(10):
        ticket = cap.reserve(500000, 30000, 0.1)
        cap.settle(ticket, input_tokens=500000, output_tokens=30000, cost=0.1)
    assert cap.input_tokens == 5000000
    assert cap.output_tokens == 300000
    assert cap.requests == 10


def test_expired_case_rejects_admission():
    """Count elapsed wall time before sending a request."""
    cap = llm.RunLimits()
    cap.started = time.time() - 601
    with pytest.raises(TimeoutError):
        cap.reserve(1, 1, 0.01)


def test_chat_sdk_nullable_cache_usage_is_estimated():
    """SDK model_dump includes null cache-write fields even for an ordinary cache read."""
    from openai.types.completion_usage import CompletionUsage, PromptTokensDetails

    usage = CompletionUsage(
        prompt_tokens=1000,
        completion_tokens=100,
        total_tokens=1100,
        prompt_tokens_details=PromptTokensDetails(cached_tokens=0),
    ).model_dump()
    amount, kind = llm.usage_cost(usage, {"prompt": 0.000001, "completion": 0.000004})
    assert amount == pytest.approx(0.0014) and kind == "estimated"

def test_long_context_cost_uses_full_session_tier():
    """The model's published long-context rates apply to both input and output."""
    prices = {
        "prompt": ".0000025",
        "completion": ".000015",
        "input_cache_read": ".00000025",
        "long_context_threshold": 272000,
        "long_input_multiplier": 2,
        "long_output_multiplier": 1.5,
    }
    amount, _ = llm.usage_cost(
        {
            "prompt_tokens": 300000,
            "prompt_tokens_details": {"cached_tokens": 100000},
            "completion_tokens": 1000,
        },
        prices,
    )
    assert amount == pytest.approx(1.0725)

def test_modern_model_cache_writes_are_charged_once_at_the_actual_lifetime_rate():
    """Writes replace ordinary input, then the full-request context tier applies."""
    amount, kind = llm.usage_cost(
        {
            "prompt_tokens": 300000,
            "completion_tokens": 1000,
            "prompt_tokens_details": {
                "cached_tokens": 100000,
                "cache_write_tokens": 50000,
                "cache_write_tokens_details": {
                    "ttl_12h_tokens": 10000,
                    "ttl_30m_tokens": 40000,
                },
            },
        },
        {
            "prompt": ".000008",
            "completion": ".00004",
            "input_cache_read": ".0000004",
            "input_cache_write": ".00001",
            "input_cache_write_12h": ".00002",
            "long_context_threshold": 272000,
            "long_input_multiplier": 2,
            "long_output_multiplier": 1.5,
        },
    )
    assert kind == "estimated"
    assert amount == pytest.approx(3.74)

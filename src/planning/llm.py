"""Case admission, provider configuration state and credit accounting."""

import hashlib
import json
import re
import time
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path
from typing import Any

from openai import APIError, AsyncOpenAI

from planning.store import Store

CASE_BUDGET_USD = 5.0
CASE_DEADLINE_SECONDS = 600

RUN_LIMITS: ContextVar["RunLimits | None"] = ContextVar("run_limits", default=None)


LOCAL_TOKENIZER_ROOT = Path(__file__).resolve().parents[2] / "artifacts/tokenizers"


@lru_cache(maxsize=4)
def local_tokenizer(folder: Path) -> Any:
    """Read pinned official encoding assets locally; no runtime download is possible."""
    import tiktoken
    from tiktoken.load import load_tiktoken_bpe

    rank, config = folder / "o200k_base.tiktoken", folder / "o200k_base.json"
    if not rank.exists() or not config.exists():
        return None
    if (
        hashlib.sha256(rank.read_bytes()).hexdigest()
        != "446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d"
        or hashlib.sha256(config.read_bytes()).hexdigest()
        != "28cafc5d17c9a93063ee3a7bb3b353f31a1b62502aeee8e09203c2335c928dcf"
    ):
        return None
    return tiktoken.Encoding(
        **json.loads(config.read_text()), mergeable_ranks=load_tiktoken_bpe(str(rank))
    )


def input_allowance(
    request: dict[str, Any], model: str, *, images: int
) -> tuple[int, str]:
    """Reserve complete wire text with 2x token headroom plus protocol/image allowances."""
    wire = json.dumps(request, ensure_ascii=False)
    byte_ceiling = len(wire.encode()) + 1024 + images * 10000
    model_name = model.rsplit("/", 1)[-1]
    encoder = (
        local_tokenizer(LOCAL_TOKENIZER_ROOT)
        if model_name.startswith(("gpt-6", "gpt-5", "gpt-4o", "gpt-4.1", "o3", "o4"))
        else None
    )
    if encoder is None:
        return byte_ceiling, "byte_ceiling"
    token_reserve = 2 * len(encoder.encode_ordinary(wire)) + 1024 + images * 10000
    if token_reserve >= byte_ceiling:
        return byte_ceiling, "byte_ceiling"
    return token_reserve, "local_o200k_double_plus_overhead_images"


class BudgetExceededError(RuntimeError):
    pass


class ProviderRequestError(RuntimeError):
    """Record provider failures without including the response body or headers."""

    def __init__(self, exc: APIError):
        status = getattr(exc, "status_code", None)
        request_id = getattr(exc, "request_id", None)
        if not isinstance(request_id, str) or not re.fullmatch(
            r"req_[A-Za-z0-9_-]{1,100}", request_id
        ):
            request_id = "unavailable"
        super().__init__(
            f"OpenAI {type(exc).__name__}; status={status if isinstance(status, int) else 'unavailable'}; request_id={request_id}"
        )


class RunLimits:
    """Track one case's deadline, spending and usage."""

    def __init__(
        self,
        *,
        budget_usd: float = CASE_BUDGET_USD,
        deadline_seconds: float = CASE_DEADLINE_SECONDS,
    ) -> None:
        if not 0 <= budget_usd <= CASE_BUDGET_USD or not 0 < deadline_seconds <= CASE_DEADLINE_SECONDS:
            raise ValueError("Invalid case spending allowance or deadline")
        self.budget_usd = budget_usd
        self.deadline_seconds, self.started = deadline_seconds, time.time()
        self.requests = self.input_tokens = self.output_tokens = 0
        self.cost_usd = 0.0
        self.reservations: dict[str, tuple[int, int, float]] = {}

    def check(self) -> None:
        """Check wall time and actual settled usage without erasing overages."""
        if time.time() - self.started >= self.deadline_seconds:
            raise TimeoutError("Case wall-clock deadline exceeded")
        if self.cost_usd > self.budget_usd:
            raise BudgetExceededError("Case spending exceeded its allowance")

    def remaining_seconds(self) -> float:
        """Include queueing and previous stages in each request's timeout."""
        self.check()
        return self.deadline_seconds - (time.time() - self.started)

    def remaining_budget(self) -> float:
        """Dollars available after actual spend and pending calls."""
        return self.budget_usd - (self.cost_usd + sum(cost for _, _, cost in self.reservations.values()))

    def reserve(self, input_tokens: int, output_tokens: int, cost: float) -> str:
        """Reserve spend. Token estimates are for accounting on lost responses."""
        self.check()
        if self.budget_usd <= 0 or not 0 <= cost <= self.remaining_budget():
            raise BudgetExceededError("Case request would exceed its spending allowance")
        ticket = uuid.uuid4().hex
        self.requests += 1
        self.reservations[ticket] = (input_tokens, output_tokens, cost)
        return ticket

    def settle(
        self,
        ticket: str,
        *,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        cost: float | None = None,
    ) -> None:
        """Unknown attempts retain conservative token and cost exposure."""
        before = self.reservations.pop(ticket)
        self.input_tokens += before[0] if input_tokens is None else input_tokens
        self.output_tokens += before[1] if output_tokens is None else output_tokens
        self.cost_usd += before[2] if cost is None else cost

    @contextmanager
    def bind(self) -> Any:
        """Share one allowance with child tasks and every stage/model client."""
        token = RUN_LIMITS.set(self)
        try:
            yield self
        finally:
            RUN_LIMITS.reset(token)

    def metrics(self) -> dict[str, Any]:
        """Return usage and uncertainty separately from provider balance."""
        return {
            "requests": self.requests,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cost_usd": self.cost_usd,
            "inflight": len(self.reservations),
            "seconds": time.time() - self.started,
            "spending_allowance_usd": self.budget_usd,
        }


def usage_cost(usage: dict[str, Any], prices: dict[str, Any]) -> Any:
    """Prefer reported charges and otherwise estimate from measured usage."""
    if isinstance(usage.get("cost"), (int, float)):
        return float(usage["cost"]), "reported"
    prompt = usage.get("prompt_tokens") or 0
    details = usage.get("prompt_tokens_details") or {}
    cached = details.get("cached_tokens") or 0
    written = details.get("cache_write_tokens") or 0
    long_write = (details.get("cache_write_tokens_details") or {}).get(
        "ttl_12h_tokens", 0
    ) or 0
    output = usage.get("completion_tokens") or 0  # Already includes reasoning tokens.
    long = prompt > int(prices.get("long_context_threshold", 10**12))
    input_multiplier = float(prices.get("long_input_multiplier", 1)) if long else 1
    output_multiplier = float(prices.get("long_output_multiplier", 1)) if long else 1
    amount = (
        (prompt - cached - written) * float(prices.get("prompt", 0))
        + (written - long_write)
        * float(prices.get("input_cache_write", prices.get("prompt", 0)))
        + long_write
        * float(
            prices.get(
                "input_cache_write_12h",
                prices.get("input_cache_write", prices.get("prompt", 0)),
            )
        )
        + cached * float(prices.get("input_cache_read", prices.get("prompt", 0)))
    ) * input_multiplier + output * float(
        prices.get("completion", 0)
    ) * output_multiplier
    return amount, "estimated"


class Model:
    def __init__(
        self,
        client: AsyncOpenAI,
        model: str,
        prices: dict[str, Any],
        store: Store,
        *,
        max_output_tokens: int = 128000,
        reasoning_effort: str = "low",
    ) -> None:
        self.client, self.model, self.prices = client, model, prices
        self.store = store
        self.max_output_tokens = max_output_tokens
        self.reasoning_effort = reasoning_effort

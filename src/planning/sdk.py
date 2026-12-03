"""Agents SDK orchestration over the existing, locally audited admission boundary."""

import asyncio
import base64
import json
import math
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from contextvars import ContextVar
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

from agents import (
    Agent,
    ModelSettings,
    OpenAIResponsesModel,
    RunConfig,
    Runner,
    set_trace_processors,
    set_tracing_disabled,
    trace,
)
from agents.model_settings import ModelRetrySettings
from agents.tracing import TracingProcessor
from openai import APIError, AsyncOpenAI, NotGiven, Omit
from openai.types.responses import Response
from pydantic import BaseModel

from planning.llm import (
    RUN_LIMITS,
    BudgetExceededError,
    Model,
    ProviderRequestError,
    input_allowance,
    usage_cost,
)
from planning.store import digest

_CASE_TRACE: ContextVar[dict[str, Any] | None] = ContextVar(
    "planning_sdk_trace", default=None
)


def _normalize(value: Any) -> Any:
    if isinstance(value, BaseModel):
        value = value.model_dump(mode="json", exclude_none=True)
    if isinstance(value, dict):
        return {
            k: _normalize(v)
            for k, v in value.items()
            if not isinstance(v, (Omit, NotGiven))
        }
    if isinstance(value, (tuple, list)):
        return [_normalize(v) for v in value if not isinstance(v, (Omit, NotGiven))]
    return value


def _image_blocks(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, list):
        return [image for v in value for image in _image_blocks(v)]
    if isinstance(value, dict):
        return ([value] if value.get("type") == "input_image" else []) + [
            image for v in value.values() for image in _image_blocks(v)
        ]
    return []


def _trace_request(request: dict[str, Any]) -> dict[str, Any]:
    traced: dict[str, Any] = json.loads(json.dumps(request))
    for block in _image_blocks(traced):
        block["image_url"] = (
            "[local image sha256="
            + digest(str(block.get("image_url")))
            + "; see adjacent source ID]"
        )
    return traced


def _response_usage(response: Response) -> dict[str, Any]:
    """Record native Responses usage in the existing spend ledger format."""
    if (usage := response.usage) is None:
        return {}
    raw = usage.model_dump(exclude_none=True)
    return {
        "prompt_tokens": usage.input_tokens,
        "completion_tokens": usage.output_tokens,
        "total_tokens": usage.total_tokens,
        "prompt_tokens_details": raw.get("input_tokens_details", {}),
        "completion_tokens_details": {
            "reasoning_tokens": usage.output_tokens_details.reasoning_tokens
        },
        **({"cost": raw["cost"]} if isinstance(raw.get("cost"), (int, float)) else {}),
    }


class _GuardedClient:
    def __init__(self, engine: Model, run_id: str, stage: str):
        self.engine, self.run_id, self.stage = engine, run_id, stage
        self.responses = SimpleNamespace(create=self.create)

    def with_options(self, **kwargs: Any) -> "_GuardedClient":
        """SDK retry configuration must never unwrap the guarded client."""
        return self

    async def create(self, **kwargs: Any) -> Any:
        engine, limits = self.engine, RUN_LIMITS.get()
        if limits is None:
            raise BudgetExceededError("SDK execution requires shared case limits")
        request = _normalize(kwargs)
        if request.get("model") != engine.model or any(
            request.get(k)
            for k in ("stream", "previous_response_id", "conversation", "extra_body")
        ):
            raise ValueError(
                "SDK requests must use the configured model and stateless local history"
            )
        limits.check()
        request.update(
            store=False,
            reasoning={"effort": engine.reasoning_effort},
            parallel_tool_calls=False,
        )
        request["include"] = sorted(
            set(request.get("include") or []) | {"reasoning.encrypted_content"}
        )
        images = _image_blocks(request)
        for image in images:
            import pymupdf

            url = image.get("image_url", "")
            if not url.startswith("data:image/jpeg;base64,"):
                raise ValueError("Case images require a local bounded JPEG")
            pix = pymupdf.Pixmap(
                base64.b64decode(url.split(",", 1)[1], validate=True)
            )
            if max(pix.width, pix.height) > 1600:
                raise ValueError(
                    "Case image geometry exceeds its conservative allowance"
                )
        traced = _trace_request(request)
        input_bound, method = input_allowance(
            traced, engine.model, images=len(images)
        )
        rate = max(
            float(engine.prices.get(k, 0))
            for k in ("prompt", "input_cache_write", "input_cache_write_12h")
        )
        long_context = input_bound > int(engine.prices.get("long_context_threshold", 10**12))
        input_cost = input_bound * rate * (
            float(engine.prices.get("long_input_multiplier", 1)) if long_context else 1
        )
        output_rate = float(engine.prices["completion"]) * (
            float(engine.prices.get("long_output_multiplier", 1)) if long_context else 1
        )
        funds_for_output = limits.remaining_budget() - input_cost
        if funds_for_output < 0:
            raise BudgetExceededError("Case request input would exceed the remaining spending allowance")
        max_tokens = request.get("max_output_tokens") or engine.max_output_tokens
        if output_rate > 0:
            max_tokens = min(max_tokens, math.floor(funds_for_output / output_rate))
        if max_tokens <= 0:
            raise BudgetExceededError("Case spending allowance exhausted")
        request["max_output_tokens"] = traced["max_output_tokens"] = max_tokens
        reservation = input_cost + max_tokens * output_rate
        case_ticket = limits.reserve(input_bound, max_tokens, reservation)
        engine.store.event(
            self.run_id,
            "request.cost_reservation",
            {
                "stage": self.stage,
                "estimation_method": method,
                "estimated_input_tokens": input_bound,
                "images": len(images),
                "reserved_usd": reservation,
            },
        )
        started, call_id = time.time(), uuid.uuid4().hex
        try:
            async with asyncio.timeout(limits.remaining_seconds()):
                response = await engine.client.responses.create(**request)
        except BaseException as exc:
            rejected = getattr(exc, "status_code", None) in (
                400,
                401,
                403,
                404,
                422,
            )
            amount, kind = (
                (0, "rejected") if rejected else (reservation, "reserved_unknown")
            )
            limits.settle(
                case_ticket,
                input_tokens=0 if rejected else None,
                output_tokens=0 if rejected else None,
                cost=amount,
            )
            engine.store.call(
                id=call_id,
                run_id=self.run_id,
                stage=self.stage,
                model=engine.model,
                started=started,
                elapsed=time.time() - started,
                request=json.dumps(traced),
                response=None,
                usage=None,
                cost=amount,
                cost_kind=kind,
                error=type(exc).__name__,
            )
            if isinstance(exc, APIError):
                raise ProviderRequestError(exc) from None
            raise
        usage: dict[str, Any] = {}
        amount, kind = reservation, "reserved_unknown"
        try:
            usage = _response_usage(response)
            if usage:
                amount, kind = usage_cost(usage, engine.prices)
        except Exception as exc:
            engine.store.event(
                self.run_id,
                "usage.accounting_failed",
                {"call_id": call_id, "error": type(exc).__name__},
            )
        limits.settle(
            case_ticket,
            input_tokens=usage.get("prompt_tokens"),
            output_tokens=usage.get("completion_tokens"),
            cost=amount,
        )
        engine.store.call(
            id=call_id,
            run_id=self.run_id,
            stage=self.stage,
            model=engine.model,
            started=started,
            elapsed=time.time() - started,
            request=json.dumps(traced),
            response=response.model_dump_json(),
            usage=json.dumps(usage),
            cost=amount,
            cost_kind=kind,
            error=None,
        )
        limits.check()
        return response


def make_sdk_model(engine: Model, run_id: str, stage: str) -> OpenAIResponsesModel:
    """Use SDK tool orchestration without creating a client, fallback or retry loop."""
    if stage not in {"officer_investigate", "policy_author"}:
        raise ValueError("Unsupported SDK stage")
    if isinstance(engine.client, AsyncOpenAI) and engine.client.max_retries != 0:
        raise ValueError("The configured provider client must disable retries")
    _configure_tracing()
    return OpenAIResponsesModel(
        model=engine.model,
        openai_client=cast(AsyncOpenAI, _GuardedClient(engine, run_id, stage)),
    )


async def run_agent(
    agent: Agent[Any], input: Any, *, context: Any = None, max_turns: int | None = None
) -> Any:
    """Let the SDK handle tool turns within the case deadline and spending allowance."""
    return await Runner.run(
        agent,
        input,
        context=context,
        max_turns=max_turns,
        run_config=RunConfig(
            tracing_disabled=_CASE_TRACE.get() is None,
            trace_include_sensitive_data=True,
            model_settings=ModelSettings(
                store=False,
                parallel_tool_calls=False,
                retry=ModelRetrySettings(max_retries=0),
            ),
        ),
    )


class _LocalTraceProcessor(TracingProcessor):
    """Retain SDK spans locally; replace the SDK's network exporter entirely."""

    def on_trace_start(self, trace: Any) -> None:
        if info := _CASE_TRACE.get():
            info["_payload"].append(trace.export())

    def on_span_end(self, span: Any) -> None:
        info = _CASE_TRACE.get()
        if info and span.trace_id == info["trace_id"]:
            raw = _normalize(span.export())
            # Error bodies can echo HTTP authorization; normal source/tool/model content stays complete.
            if raw.get("error"):
                raw["error"] = {"message": "See local run error", "data": {}}
            info["_payload"].append(raw)

    def on_trace_end(self, trace: Any) -> None:
        pass

    def on_span_start(self, span: Any) -> None:
        pass

    def force_flush(self) -> None:
        pass

    def shutdown(self) -> None:
        pass


def _configure_tracing() -> None:
    set_trace_processors([_LocalTraceProcessor()])
    set_tracing_disabled(False)


@asynccontextmanager
async def case_trace(
    engine: Model, run_id: str, case_id: str | None, *, workflow_name: str = "Planning case assessment"
) -> AsyncIterator[dict[str, Any]]:
    """One complete local trace per case, including failures; no export or dashboard URL."""
    _configure_tracing()
    if _CASE_TRACE.get() is not None:
        raise ValueError("A case trace already owns this assessment")
    folder = engine.store.path.parent / "runs" / run_id
    folder.mkdir(parents=True, exist_ok=True)
    info: dict[str, Any] = {
        "run_id": run_id,
        "case_id": case_id,
        "model": engine.model,
        "trace_id": "trace_" + uuid.uuid4().hex,
        "trace_file": str((folder / "trace.json").resolve()),
        "destination": "local",
        "provider_export": False,
        "_payload": [],
    }
    token = _CASE_TRACE.set(info)
    try:
        with trace(workflow_name, trace_id=info["trace_id"]):
            yield info
    finally:
        _CASE_TRACE.reset(token)
        spans = info.pop("_payload")
        info["span_count"] = len(spans)
        calls = []
        for row in engine.store.db.execute("SELECT * FROM calls WHERE run_id=? ORDER BY started", (run_id,)):
            call = dict(row)
            for key in ("request", "response", "usage"):
                call[key] = json.loads(call[key]) if call[key] else None
            calls.append(call)
        info["model_call_count"] = len(calls)
        Path(info["trace_file"]).write_text(json.dumps({**info, "spans": spans, "model_calls": calls}, indent=2) + "\n")
        engine.store.event(run_id, "sdk.local_trace", info)

"""SDK tool turns must pass through the existing case admission boundary."""

import asyncio
import importlib
import json
from types import SimpleNamespace

import pytest
from agents import Agent, ModelSettings, function_tool
from openai.types.responses import Response

from planning.llm import BudgetExceededError, Model, ProviderRequestError, RunLimits
from planning.store import Store


def sdk_module():
    """Load the real adapter and fail clearly before it exists."""
    assert importlib.util.find_spec("planning.sdk"), (
        "A guarded Agents SDK adapter is required"
    )
    return importlib.import_module("planning.sdk")


def reply(output=None):
    """Build the installed OpenAI SDK's complete response contract."""
    return Response.model_validate(
        {
            "id": "resp_fixture",
            "object": "response",
            "created_at": 1,
            "status": "completed",
            "model": "gpt-6.2-sol",
            "output": output
            or [
                {
                    "type": "message",
                    "id": "msg_fixture",
                    "role": "assistant",
                    "status": "completed",
                    "content": [
                        {"type": "output_text", "text": "done", "annotations": []}
                    ],
                }
            ],
            "parallel_tool_calls": False,
            "tool_choice": "auto",
            "tools": [],
            "usage": {
                "input_tokens": 100,
                "input_tokens_details": {"cached_tokens": 20, "cache_write_tokens": 0},
                "output_tokens": 10,
                "output_tokens_details": {"reasoning_tokens": 3},
                "total_tokens": 110,
            },
        }
    )


def tool_call(name, arguments="{}"):
    """Ask Runner to invoke a real local function tool."""
    return reply(
        [
            {
                "type": "function_call",
                "id": "fc_fixture",
                "call_id": "call_fixture",
                "name": name,
                "arguments": arguments,
                "status": "completed",
            }
        ]
    )


def setup_engine(tmp_path, create, post=None):
    """Replace only provider I/O; preserve the real store and admission owners."""
    store = Store(tmp_path / "db.sqlite3")
    client = SimpleNamespace(responses=SimpleNamespace(create=create), post=post)
    engine = Model(
        client,
        "gpt-6.2-sol",
        {"prompt": 0.000001, "input_cache_read": 0.0000001, "completion": 0.000004},
        store,
    )
    return engine


def agent_for(sdk, engine, tools=(), stage="officer_investigate"):
    """Bind an SDK Agent to one stage and explicit output allowance."""
    return Agent(
        name="Planning investigator",
        model=sdk.make_sdk_model(engine, "run_fixture", stage),
        model_settings=ModelSettings(max_tokens=100),
        tools=list(tools),
    )


@pytest.mark.parametrize("effort", ["low", "medium"])
def test_sdk_tool_continuation_records_each_attempt(tmp_path, effort):
    """Dropping the guard on a continuation would lose its cost and local trace."""
    sdk = sdk_module()
    requests = []

    async def create(**request):
        requests.append(request)
        if len(requests) == 1:
            response = tool_call("inspect_sources").model_dump()
            response["output"].insert(
                0,
                {
                    "type": "reasoning",
                    "id": "rs_fixture",
                    "summary": [],
                    "encrypted_content": "opaque_fixture",
                },
            )
            return Response.model_validate(response)
        return reply()

    @function_tool
    def inspect_sources() -> str:
        """Read the bounded evidence fixture."""
        return "source evidence"

    engine = setup_engine(tmp_path, create)
    engine.reasoning_effort = effort
    cap = RunLimits(budget_usd=1)

    async def run():
        with cap.bind():
            return await sdk.run_agent(
                agent_for(sdk, engine, [inspect_sources]), "Investigate"
            )

    assert asyncio.run(run()).final_output == "done"
    rows = list(engine.store.db.execute("select * from calls order by started"))
    assert len(rows) == cap.requests == 2
    assert cap.input_tokens == 200 and cap.output_tokens == 20
    assert cap.cost_usd == pytest.approx(0.000244)
    assert not cap.reservations
    assert json.loads(rows[1]["request"])["input"][-1]["type"] == "function_call_output"
    assert any(
        item.get("name") == "inspect_sources"
        for item in json.loads(rows[0]["response"])["output"]
    )
    assert all(
        r["store"] is False and r["reasoning"]["effort"] == effort for r in requests
    )
    assert all(
        "previous_response_id" not in r and "conversation" not in r for r in requests
    )
    assert "reasoning.encrypted_content" in requests[0]["include"]
    assert any(
        item.get("encrypted_content") == "opaque_fixture"
        for item in requests[1]["input"]
    )


def test_sdk_continuation_cannot_bypass_spending_cap(tmp_path):
    """A second SDK turn must stop before exceeding the first turn's case cap."""
    sdk = sdk_module()
    requests = []

    async def create(**request):
        requests.append(request)
        response = tool_call("inspect_sources")
        assert response.usage is not None
        response.usage.cost = 0.9999
        return response

    @function_tool
    def inspect_sources() -> str:
        """Read evidence."""
        return "evidence"

    engine = setup_engine(tmp_path, create)
    cap = RunLimits(budget_usd=1)

    async def run():
        with cap.bind():
            await sdk.run_agent(
                agent_for(sdk, engine, [inspect_sources]), "Investigate"
            )

    with pytest.raises(BudgetExceededError):
        asyncio.run(run())
    assert len(requests) == cap.requests == 1
    assert not cap.reservations


def test_child_runner_shares_parent_aggregate_cap(tmp_path):
    """Nested Runner calls cannot acquire a fresh case request allowance."""
    sdk = sdk_module()
    requests = []

    async def create(**request):
        requests.append(request)
        response = tool_call("delegate_questions") if len(requests) == 1 else reply()
        assert response.usage is not None
        response.usage.cost = 0.49995
        return response

    engine = setup_engine(tmp_path, create)

    @function_tool
    async def delegate_questions() -> str:
        """Investigate one narrow evidence question."""
        child = agent_for(sdk, engine)
        return (await sdk.run_agent(child, "One question", max_turns=1)).final_output

    cap = RunLimits(budget_usd=1)

    async def run():
        with cap.bind():
            await sdk.run_agent(
                agent_for(sdk, engine, [delegate_questions]), "Investigate"
            )

    with pytest.raises(BudgetExceededError):
        asyncio.run(run())
    assert cap.requests == len(requests) == 2
    assert {r[0] for r in engine.store.db.execute("select stage from calls")} == {
        "officer_investigate",
    }


@pytest.mark.parametrize("rejection", ["budget", "unbound"])
def test_rejected_admission_never_reaches_provider(tmp_path, rejection):
    """Removing the case budget gate would dispatch this denied request."""
    sdk = sdk_module()
    requests = []

    async def create(**request):
        requests.append(request)
        return reply()

    engine = setup_engine(tmp_path, create)
    cap = RunLimits(budget_usd=0)

    async def run():
        if rejection == "unbound":
            await sdk.run_agent(agent_for(sdk, engine), "Investigate")
        else:
            with cap.bind():
                await sdk.run_agent(agent_for(sdk, engine), "Investigate")

    with pytest.raises(BudgetExceededError):
        asyncio.run(run())
    assert not requests and cap.requests == 0
    assert not cap.reservations


@pytest.mark.parametrize("status", [400, 500])
def test_sdk_http_failures_are_not_retried_and_uncertain_exposure_is_kept(
    tmp_path, status
):
    """Server failures retain their reservation and never start another attempt."""
    import httpx2 as httpx
    from openai import BadRequestError, InternalServerError

    sdk = sdk_module()
    attempts = []

    async def create(**request):
        attempts.append(request)
        error = BadRequestError if status == 400 else InternalServerError
        raise error(
            "sensitive provider body",
            response=httpx.Response(
                status, request=httpx.Request("POST", "https://offline.invalid")
            ),
            body={},
        )

    engine = setup_engine(tmp_path, create)
    cap = RunLimits(budget_usd=1)

    async def run():
        with cap.bind():
            await sdk.run_agent(agent_for(sdk, engine), "Investigate")

    with pytest.raises(ProviderRequestError, match=f"status={status}") as exc:
        asyncio.run(run())
    assert "sensitive provider body" not in str(exc.value)
    assert len(attempts) == cap.requests == 1
    row = engine.store.db.execute("select * from calls").fetchone()
    assert row["cost_kind"] == ("rejected" if status == 400 else "reserved_unknown")
    assert (cap.cost_usd == 0) is (status == 400)
    assert (cap.input_tokens == 0) is (status == 400)
    assert not cap.reservations


def test_deadline_cancels_provider_and_retains_exposure(tmp_path):
    """Removing the actual request timeout would leave the provider task alive."""
    sdk = sdk_module()

    async def create(**request):
        await asyncio.sleep(10)
        return reply()

    engine = setup_engine(tmp_path, create)
    cap = RunLimits(budget_usd=1, deadline_seconds=0.03)

    async def run():
        with cap.bind():
            await sdk.run_agent(agent_for(sdk, engine), "Investigate")

    with pytest.raises(TimeoutError):
        asyncio.run(run())
    assert cap.requests == 1 and cap.cost_usd > 0
    assert not cap.reservations
    assert (
        engine.store.db.execute("select error from calls").fetchone()[0]
        == "TimeoutError"
    )


def test_case_trace_keeps_full_content_locally_without_provider_export(tmp_path):
    """Even with content tracing enabled, no dashboard/export request is permitted."""
    from agents.tracing import function_span

    sdk = sdk_module()
    attempts = []

    async def create(**request):
        return reply()

    async def post(*args, **kwargs):
        attempts.append(args)
        raise AssertionError("Trace export is forbidden")

    engine = setup_engine(tmp_path, create, post)
    cap = RunLimits(budget_usd=1)

    async def run():
        with cap.bind():
            async with sdk.case_trace(engine, "run_fixture", "case_fixture") as info:
                with function_span("inspect_sources", input="Original case content", output="Cited policy evidence"):
                    await sdk.run_agent(agent_for(sdk, engine), "Investigate the originals")
            return info

    info = asyncio.run(run())
    assert attempts == []
    assert info["destination"] == "local" and info["provider_export"] is False
    assert "trace_url" not in info
    from pathlib import Path
    local = Path(info["trace_file"]).read_text()
    assert "Original case content" in local and "Cited policy evidence" in local
    assert "Investigate the originals" in local
    assert info["span_count"] >= 2
    assert cap.requests == 1


def test_nested_tool_image_trace_hashes_pixels_without_losing_local_identity(tmp_path):
    """Tool outputs contain nested images outside ordinary message content blocks."""
    import base64

    import pymupdf

    sdk = sdk_module()
    requests = []
    doc = pymupdf.open()
    doc.new_page(width=10, height=10)
    image = base64.b64encode(doc[0].get_pixmap().tobytes("jpeg")).decode()

    async def create(**request):
        requests.append(request)
        return reply()

    engine = setup_engine(tmp_path, create)
    cap = RunLimits(budget_usd=1)

    async def run():
        with cap.bind():
            await sdk.run_agent(
                agent_for(sdk, engine),
                [
                    {
                        "type": "function_call_output",
                        "call_id": "call_previous",
                        "output": [
                            {
                                "type": "input_image",
                                "image_url": "data:image/jpeg;base64," + image,
                            }
                        ],
                    }
                ],
            )

    asyncio.run(run())
    row = engine.store.db.execute("select request from calls").fetchone()[0]
    assert image not in row and "local image sha256=" in row
    assert requests[0]["input"][0]["output"][0]["image_url"].endswith(image)
    event = engine.store.db.execute(
        "select data from events where stage='request.cost_reservation'"
    ).fetchone()[0]
    assert json.loads(event)["images"] == 1


def test_local_trace_survives_investigation_failure_without_network(tmp_path, monkeypatch):
    """Failed cases retain inspectable trace files and never try a default exporter."""
    import socket

    from agents.tracing import function_span

    sdk = sdk_module()
    def denied(*args, **kwargs):
        raise AssertionError("Tracing attempted network access")
    monkeypatch.setattr(socket.socket, "connect", denied)
    engine = setup_engine(tmp_path, None, denied)
    observed = {}

    async def run():
        async with sdk.case_trace(engine, "run_fixture", "case_fixture") as info:
            observed.update(info)
            with function_span("inspect_sources", input="Partial investigation"):
                raise ValueError("Fixture investigation stopped")

    with pytest.raises(ValueError, match="investigation stopped"):
        asyncio.run(run())
    files = list(tmp_path.glob("runs/run_fixture/trace.json"))
    assert len(files) == 1 and "Partial investigation" in files[0].read_text()
    event = engine.store.db.execute("select data from events where stage='sdk.local_trace'").fetchone()
    assert event and json.loads(event[0])["provider_export"] is False


def test_sdk_clients_share_pending_cost_reservations(tmp_path, monkeypatch):
    """Apply the case spending allowance across SDK clients."""
    sdk = sdk_module()
    monkeypatch.setattr(sdk, "input_allowance", lambda *args, **kwargs: (1000, "fixture"))
    requests = []

    async def create(**request):
        requests.append(request)
        await asyncio.sleep(0.01)
        return reply()

    engines = [setup_engine(tmp_path, create) for _ in range(2)]
    cap = RunLimits(budget_usd=0.002)

    async def run():
        with cap.bind():
            return await asyncio.gather(
                *(sdk.run_agent(agent_for(sdk, engine), "Read the case") for engine in engines),
                return_exceptions=True,
            )

    outcomes = asyncio.run(run())
    assert requests and len(requests) == cap.requests == 1
    assert sum(isinstance(outcome, BudgetExceededError) for outcome in outcomes) == 1
    assert not cap.reservations


def test_sdk_handles_more_than_eight_turns(tmp_path):
    """Continue an investigation whose cost and time remain within the limits."""
    sdk = sdk_module()
    requests = []

    async def create(**request):
        requests.append(request)
        if len(requests) == 11:
            return reply()
        response = tool_call("inspect_sources")
        response.output[0].id += str(len(requests))
        response.output[0].call_id += str(len(requests))
        return response

    @function_tool
    def inspect_sources() -> str:
        """Read evidence."""
        return "Evidence."

    engine = setup_engine(tmp_path, create)
    cap = RunLimits()

    async def run():
        with cap.bind():
            return await sdk.run_agent(agent_for(sdk, engine, [inspect_sources]), "Review")

    assert asyncio.run(run()).final_output == "done"
    assert cap.requests == 11


@pytest.mark.parametrize("cause", ["cache_price", "wall_deadline"])
def test_sdk_denies_unsafe_admission_before_dispatch(tmp_path, cause):
    """Cache-write exposure and wall-clock limits apply before SDK calls."""
    import time

    sdk = sdk_module()
    async def create(**request):
        pytest.fail("Rejected case reached the provider")

    engine = setup_engine(tmp_path, create)
    cap = RunLimits(budget_usd=1)
    if cause == "cache_price":
        engine.prices["input_cache_write"] = 1

    if cause == "wall_deadline":
        cap.started = time.time() - 601

    async def run():
        with cap.bind():
            await sdk.run_agent(agent_for(sdk, engine), "X" * 1800)

    with pytest.raises(TimeoutError if cause == "wall_deadline" else BudgetExceededError):
        asyncio.run(run())
    assert cap.requests == 0 and not cap.reservations
    assert cap.cost_usd == 0
    assert not engine.store.db.execute("SELECT id FROM calls").fetchall()


def test_sdk_accounting_failure_retains_provider_response_and_reservation(tmp_path, monkeypatch):
    """An unexpected cost field cannot lose an attempted request or its exposure."""
    sdk = sdk_module()

    async def create(**request):
        return reply()

    def fail_cost(*args):
        raise ValueError("Unknown future usage encoding")

    monkeypatch.setattr(sdk, "usage_cost", fail_cost)
    engine = setup_engine(tmp_path, create)
    cap = RunLimits(budget_usd=1)

    async def run():
        with cap.bind():
            return await sdk.run_agent(agent_for(sdk, engine), "Read the case")

    assert asyncio.run(run()).final_output == "done"
    row = engine.store.db.execute("SELECT * FROM calls").fetchone()
    assert json.loads(row["response"])["id"] == "resp_fixture"
    assert row["cost_kind"] == "reserved_unknown"
    assert row["cost"] == cap.cost_usd > 0
    assert not cap.reservations
    assert engine.store.db.execute(
        "SELECT stage FROM events WHERE stage = 'usage.accounting_failed'"
    ).fetchone()


def test_sdk_accounts_for_native_response_cache_and_provider_price(tmp_path):
    """Responses usage reaches the historical spend ledger intact."""
    sdk = sdk_module()

    async def create(**request):
        response = reply().model_dump()
        response["usage"]["cost"] = 0.01
        response["usage"]["input_tokens_details"].update(
            cache_write_tokens=10, cache_write_tokens_details={"ttl_12h_tokens": 5}
        )
        return Response.model_validate(response)

    engine = setup_engine(tmp_path, create)
    cap = RunLimits(budget_usd=1)

    async def run():
        with cap.bind():
            return await sdk.run_agent(agent_for(sdk, engine), "Read the case")

    assert asyncio.run(run()).final_output == "done"
    row = engine.store.db.execute("SELECT * FROM calls").fetchone()
    usage = json.loads(row["usage"])
    assert usage["prompt_tokens_details"]["cache_write_tokens_details"]["ttl_12h_tokens"] == 5
    assert usage["completion_tokens_details"]["reasoning_tokens"] == 3
    assert row["cost_kind"] == "reported" and row["cost"] == pytest.approx(0.01)

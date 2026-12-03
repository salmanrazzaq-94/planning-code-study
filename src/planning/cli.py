"""Offline preparation and one bounded planning-assessment command."""

import asyncio
import json
from pathlib import Path

import typer

from planning.applicability import reviewed_selection
from planning.config import DEFAULT_MODEL, create_model
from planning.corpus import case_pages, ingest
from planning.evaluation import score_saved_drafts
from planning.knowledge import (
    assemble_policy_knowledge,
    case_knowledge,
    read_knowledge,
    save_policy_knowledge,
    validate_policy_knowledge,
)
from planning.llm import CASE_BUDGET_USD, CASE_DEADLINE_SECONDS, RunLimits
from planning.officer import run_assessment
from planning.policy_author import (
    PolicyAuthorOutput,
    author_policy_notes,
    install_policy_notes,
)
from planning.policy_catalogue import rebuild_catalogue
from planning.store import Store, exclusive_runtime

app = typer.Typer(
    help="Local source-grounded planning drafts",
    no_args_is_help=True,
    pretty_exceptions_show_locals=False,
)


@app.command("prepare-knowledge")
@exclusive_runtime
def prepare(
    runtime: Path = Path("runtime/planning"),
    rebuild: bool = False,
    author_output: Path | None = None,
    live: bool = False,
    model: str = DEFAULT_MODEL,
) -> None:
    """Prepare the policy bank, with optional source-grounded authoring."""
    root = Path.cwd()
    if (live or author_output is not None) and not rebuild:
        raise typer.BadParameter("Policy authoring requires --rebuild")
    if live and author_output is not None:
        raise typer.BadParameter("Choose either --live or --author-output")
    if live and (root / ".PAID_RUNS_DISABLED").exists():
        raise typer.BadParameter("Live policy authoring is disabled in this checkout")
    store = Store(runtime / "planning.sqlite3")
    corpus = ingest(root / "data", store, policies_only=True)
    reconstructed = rebuild_catalogue(root, store) if rebuild else None
    bank = assemble_policy_knowledge(root, store, rebuilt=reconstructed)
    paid_calls = 0
    if author_output is not None:
        try:
            notes = PolicyAuthorOutput.model_validate_json(author_output.read_text())
            bank = install_policy_notes(store, bank, notes)
        except (OSError, ValueError) as exc:
            raise typer.BadParameter(str(exc)) from exc
    elif live:
        limits = RunLimits()
        engine = create_model(root, store, model, live=True, limits=limits)
        bank, notes = asyncio.run(author_policy_notes(engine, bank, limits))
        paid_calls = limits.requests
        (runtime / "policy-author-output.json").write_text(
            notes.model_dump_json(indent=2) + "\n"
        )
    if live or author_output is not None:
        validate_policy_knowledge(root, store, bank)
    save_policy_knowledge(store, bank)
    typer.echo(
        json.dumps(
            {
                "paid_calls": paid_calls,
                "catalogue_input": "originals" if rebuild else "shipped_seed",
                "corpus": corpus,
                "canonical_policies": len(bank.records),
                "draft_review_links": sum(len(record.draft_review_hints) for record in bank.records),
                "case_knowledge_mode": "cold_originals",
            },
            indent=2,
        )
    )


@app.command()
def evaluate(
    drafts: list[Path] = typer.Argument(..., exists=True, dir_okay=False, readable=True),
) -> None:
    """Score saved drafts against available references without model calls."""
    try:
        summary = score_saved_drafts(Path.cwd(), drafts)
    except (KeyError, TypeError, ValueError, OSError) as exc:
        raise typer.BadParameter(f"Could not score saved drafts: {exc}") from exc
    typer.echo(json.dumps(summary, indent=2))


@app.command()
@exclusive_runtime
def assess(
    case_id: str,
    model: str = DEFAULT_MODEL,
    runtime: Path = Path("runtime/planning"),
    dry_run: bool = False,
    evaluate: bool = False,
    live: bool = False,
    reasoning_effort: str = "low",
) -> None:
    """Investigate one case from originals; labels enter only after a tool-written draft."""
    if not case_id.strip():
        raise typer.BadParameter("Provide a case ID")
    if live and dry_run:
        raise typer.BadParameter("Choose either --live or --dry-run")
    limits = RunLimits()
    root = Path.cwd()
    store = Store(runtime / "planning.sqlite3")
    ingest(root / "data", store, case_id=case_id)
    bank = read_knowledge(root, store)
    case = case_knowledge(store, case_id, root=root)
    if not case.source_manifest:
        raise ValueError("Unknown case")
    if not live:
        fixed, _ = reviewed_selection(case, bank)
        pages = case_pages(store, case_id)
        typer.echo(
            json.dumps(
                {
                    "case_id": case_id,
                    "paid_calls": 0,
                    "model": model,
                    "canonical_policy_records": len(bank.records),
                    "reviewed_dispositions": fixed,
                    "selection_requires_model_review": True,
                    "missing_document_distillations": case.missing_documents,
                    "case_knowledge_mode": "cold_originals",
                    "case_limits": {"budget_usd": CASE_BUDGET_USD, "timeout_seconds": CASE_DEADLINE_SECONDS},
                    "payload_sizes_bytes": {
                        "case_ledger": len(case.model_dump_json().encode()),
                        "policy_inventory": len(json.dumps(bank.inventory(compact=True)).encode()),
                        "all_operative_policy_text": sum(
                            len(c.quote.encode())
                            for p in bank.records
                            for c in p.clauses
                        ),
                        "original_case_text": sum(
                            len(p["text"].encode()) for p in pages
                        ),
                    },
                    "note": "Offline readiness, not accuracy, complete wire sizing, cost or speed evidence.",
                },
                indent=2,
            )
        )
        return
    engine = create_model(root, store, model, live=live, reasoning_effort=reasoning_effort, limits=limits)
    result = asyncio.run(
        run_assessment(root, store, engine, case_id, bank, limits=limits, evaluate=evaluate)
    )
    typer.echo(
        json.dumps(
            {
                "run_id": result["run_id"],
                "decision": result["draft"]["decision"],
                "metrics": result["metrics"],
                "evaluation": result.get("evaluation"),
                "trace": {k: result["trace"].get(k) for k in ("trace_id", "trace_file", "destination", "provider_export", "span_count")},
            },
            indent=2,
        )
    )

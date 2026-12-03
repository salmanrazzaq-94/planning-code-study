"""Regressions for the single planning workflow; provider responses are fixtures."""

import importlib.util
import json
from pathlib import Path

import pytest


def test_only_one_assessment_workflow_exists():
    """The fresh application has no experimental engines or manual draft override."""
    assert importlib.util.find_spec("planning.cli"), "Missing single-workflow CLI"
    from typer.testing import CliRunner

    from planning.cli import app

    commands = {
        c.name or c.callback.__name__.replace("_", "-") for c in app.registered_commands
    }
    assert commands == {"prepare-knowledge", "assess", "evaluate"}
    runner = CliRunner()
    prepare_help = runner.invoke(app, ["prepare-knowledge", "--help"]).output
    assert "--author-output" in prepare_help
    authoring_without_rebuild = runner.invoke(app, ["prepare-knowledge", "--live"])
    assert authoring_without_rebuild.exit_code != 0
    assert "Policy authoring requires --rebuild" in authoring_without_rebuild.stderr
    help_text = runner.invoke(app, ["assess", "--help"]).output
    for option in (
        "--strategy",
        "--specialists",
        "--reader-model",
        "--draft-path",
        "--resume-run",
    ):
        assert option not in help_text
    for module in (
        "workflow",
        "evidence",
        "responses_transport",
        "lean",
        "criteria_pipeline",
        "pipeline",
        "engine",
        "specialists",
        "source_review",
    ):
        assert importlib.util.find_spec("planning." + module) is None


def test_prepared_policy_inventory_preserves_all_operative_text():
    """The new seed is source data, with all 73 policies and their qualifications."""
    seed = json.loads(
        (Path(__file__).resolve().parents[1] / "artifacts/policy_seed.json").read_text()
    )
    units = {u["key"]: u for u in seed["records"]}
    assert {k for k in units if k.startswith("L")} == {
        f"L{i:02d}" for i in range(1, 74)
    }
    assert {k for k in units if k.startswith("N")} == {
        f"N{i:02d}" for i in range(1, 18)
    }
    assert all(u["clauses"] for u in units.values())
    text = " ".join(" ".join(c["quote"] for c in units["L56"]["clauses"]).split())
    assert "or that capacity can be made available" in text


@pytest.mark.parametrize("number", range(1, 11))
def test_each_case_has_readable_original_documents(number):
    """Cold investigation depends on originals, not archived model distillations."""
    import pymupdf

    root = Path(__file__).resolve().parents[1]
    originals = list((root / f"data/doncaster/applications/case-{number:03d}").glob("*.pdf"))
    assert originals
    for source in originals:
        with pymupdf.open(source) as doc:
            assert doc.is_pdf and len(doc) > 0

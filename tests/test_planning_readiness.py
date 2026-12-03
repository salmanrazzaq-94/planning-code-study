"""The actual ten-case preparation path stays strictly offline."""

from pathlib import Path

from scripts.check_readiness import inspect_all


def test_all_ten_real_cases_prepare_without_credentials_or_network(tmp_path, monkeypatch):
    """Missing document knowledge is reported honestly rather than silently omitted."""
    monkeypatch.chdir(Path(__file__).resolve().parents[1])
    result = inspect_all(tmp_path / "readiness")
    assert result["provider_calls"] == 0
    assert len(result["cases"]) == 10
    assert all(c["canonical_policy_records"] == 111 for c in result["cases"])
    assert result["missing_document_reviews"] == 94
    assert all(c["case_knowledge_mode"] == "cold_originals" for c in result["cases"])
    assert not result["fresh_accuracy_measured"]

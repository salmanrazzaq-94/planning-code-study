"""Compare saved drafts with supplied reference outcomes without inference."""

import json
from collections import Counter
from pathlib import Path
from typing import Any

from decision import Decision


def compare_reference(root: Path, case_id: str, decision: Decision) -> dict[str, Any] | None:
    """Compare a completed decision with its reference when one is supplied."""
    if not case_id or case_id in {".", ".."} or Path(case_id).name != case_id:
        raise ValueError("Expected a single case identifier")
    reference = root / "data/doncaster/decisions" / case_id / "decision.json"
    if not reference.is_file():
        return None
    expected = Decision.model_validate_json(reference.read_text())
    return {
        "has_reference": True,
        "expected_decision": expected.decision.value,
        "decision_match": int(decision.decision == expected.decision),
        "expected_reason_count": len(expected.reasons),
        "generated_reason_count": len(decision.reasons),
        "expected_condition_count": len(expected.conditions),
        "generated_condition_count": len(decision.conditions),
        "semantic_alignment_status": "not_run",
        "reasons_f1": None,
        "conditions_f1": None,
    }


def score_saved_drafts(root: Path, paths: list[Path]) -> dict[str, Any]:
    """Summarize recorded decisions, reference matches and ledger coverage."""
    runs = []
    comparisons = []
    for path in paths:
        saved = json.loads(path.read_text())
        decision = Decision.model_validate(
            saved["draft"]["decision"] if "draft" in saved else saved["opinion"]
        )
        comparison = compare_reference(root, saved["case_id"], decision)
        if comparison is not None:
            comparisons.append(comparison)
        knowledge = saved.get("case_knowledge")
        ledger = None
        if knowledge is not None:
            ledger = {
                "documents_reviewed": len(knowledge["documents"]),
                "observations": dict(Counter(fact["status"] for fact in knowledge["facts"])),
            }
        metrics = saved.get("metrics", {})
        runs.append({
            "case_id": saved["case_id"],
            "run_id": saved["run_id"],
            "decision": decision.decision.value,
            "reason_count": len(decision.reasons),
            "condition_count": len(decision.conditions),
            "recorded_metrics": {
                key: metrics[key]
                for key in ("llm_calls", "cost_usd", "input_tokens", "output_tokens", "seconds")
                if key in metrics
            },
            "comparison": comparison,
            "ledger": ledger,
        })
    return {
        "provider_requests": 0,
        "reference_matches": sum(item["decision_match"] for item in comparisons),
        "reference_comparisons": len(comparisons),
        "runs": runs,
    }

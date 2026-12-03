"""Export accepted drafts and inspectable source reports."""

import json
from pathlib import Path
from typing import Any

from planning.models import Draft


def export_run(store: Any, result: Any) -> None:
    """Write a draft decision and readable source-linked assessment."""
    folder = store.path.parent / "runs" / result["run_id"]
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "assessment.json").write_text(json.dumps(result, indent=2))
    draft = Draft.model_validate(result["draft"])
    (folder / "decision.json").write_text(draft.decision.model_dump_json(indent=2))

    approval = draft.decision.decision == "approve"
    recommendation = "Approve with conditions" if approval else "Refuse"
    lines = [
        f"# Draft recommendation — {recommendation}",
        "",
        f"**Doncaster · {result['case_id']} · Officer review required**",
        "",
        draft.summary,
        "",
        "## Reasons for approval" if approval else "## Refusal grounds and planning balance",
        "",
        *(f"- {reason}" for reason in draft.decision.reasons),
    ]
    if conditions := draft.decision.conditions:
        lines.extend(
            [
                "",
                "## Proposed conditions",
                "",
                *(
                    f"{number}. {condition}"
                    for number, condition in enumerate(conditions, 1)
                ),
            ]
        )
    if unresolved := list(
        dict.fromkeys(draft.unresolved_issues + result["unresolved_references"])
    ):
        lines.extend(
            [
                "",
                "## Points for officer review",
                "",
                *(f"- {item}" for item in unresolved),
            ]
        )

    lines.extend(["", "## Findings and sources"])
    for item in result["findings"]:
        lines.extend(["", f"### {item['requirement']}", "", item["explanation"], ""])
        if policies := item["policy_id"]:
            lines.append(f"- Policy references: {', '.join(policies.split(','))}")
        if resolution := item.get("resolution"):
            lines.append(f"- Resolution: {resolution.replace('_', ' ')}")
        if option := item.get("condition_option"):
            lines.append(f"- Condition considered: {option}")
        if judgment := item.get("condition_judgment"):
            lines.append(f"- Assessment of that condition: {judgment}")
        lines.extend(
            f"- Missing evidence: {gap}" for gap in item.get("missing_evidence", [])
        )
        citations = []
        for cite in item["citations"]:
            label = (
                "Condition evidence — "
                if cite in item.get("condition_evidence", [])
                else ""
            )
            try:
                page = store.read_pages([cite["source_id"]], case_id=result["case_id"])[
                    0
                ]
            except ValueError:
                citations.append(
                    f"- {label}Unavailable or out-of-scope source `{cite['source_id']}`"
                )
                continue
            source = Path(page["path"])
            locator = (
                f", PDF page {page['page']}" if source.suffix.lower() == ".pdf" else ""
            )
            citations.append(f"- {label}{source.name}{locator}")
        if citations:
            lines.extend(["", "**Sources to check**", "", *dict.fromkeys(citations)])

    lines.extend(["", "[Full findings and source excerpts](assessment.json)", ""])
    (folder / "report.md").write_text("\n".join(lines))

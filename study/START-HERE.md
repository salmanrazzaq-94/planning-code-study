# DeployCo live code review

This rehearsal uses submission commit `10e243c2`. The submitted workflow uses one planning investigator, a local policy catalogue, a cited case ledger and a deterministic draft writer. [Submitted PR](https://github.com/deploy-co-recruitment/planning-assignment-68a05eba-6847-4985-b299-c3d28e04c295/pull/1) · [Submitted report](../REPORT.md)

- [Code map and design decisions](CODE-MAP.md)
- [Case evidence and the defence of 002 and 004](CASES.md)
- [Mock questions and answers](MOCK-INTERVIEW.md)

## Opening in about 75 seconds

> I built a command-line prototype that drafts a planning recommendation for a Doncaster officer. The officer receives reasons, conditions, exact source references and a short list of points to verify before issue.
>
> I prepared a reusable policy catalogue from the supplied originals and gave the investigator a separate case ledger. The catalogue helps it find relevant clauses. The ledger keeps observations tied to the right source, version and subject. The agent can move between the application and the governing policy when it finds an ambiguity. Python controls which documents it can open and what it can save.
>
> My main design choice was one investigator with a checked write tool. The hardest judgments were about whether a condition was feasible and whether missing evidence could change the decision. Case 003 is a good example. A step-free room makes the access condition plausible. The final draft also specifies what happens when that room is already booked.
>
> The frozen version produced drafts on all ten cases. Three of the five development recommendations matched the references. I’ll show one worked decision and explain where the evidence led me to keep the other two disagreements visible.

## Walkthrough in eight to ten minutes

| Time | Open | What to explain |
| --- | --- | --- |
| 0:00–1:15 | [Report and architecture](../REPORT.md#method) | The officer owns the decision. The tool trades a little structure for traceability while keeping related planning issues in one investigation. |
| 1:15–2:30 | [CLI entry point](../src/planning/cli.py#L103) | The CLI ingests one case and loads a prepared bank. Dry-run exits before provider construction. Show the cold ledger and compact policy inventory. |
| 2:30–4:00 | [Investigator payload](../src/planning/officer.py#L458) · [Source tools](../src/planning/investigation.py#L112) | The first input is a manifest, policy inventory, fact definitions and reviewed dispositions. The SDK calls explicit tools to fetch pages, render drawings, use the postcode fixture and record observations. |
| 4:00–5:45 | [Draft writer](../src/planning/officer.py#L215) · [Exact export](../src/planning/officer.py#L474) | Show a policy citation and the linked case evidence behind a condition. Explain the scoped map check and the exact candidate ID handoff. |
| 5:45–7:15 | [Case 003 condition](examples/case-003/report.md#proposed-conditions) | Use the two drawings and the current booking condition. Explain the condition's dependency, the concrete conflict and the fallback. |
| 7:15–8:30 | [Fresh evaluation](../REPORT.md#evaluation) | Explain 3/5 outcome agreement, 10/10 completion and the status of the holdout predictions. Be ready for 002 and 004. |
| 8:30 onward | [Costs and failure behavior](../src/planning/sdk.py#L143) · [Next steps](../REPORT.md#next-steps) | Follow the lead's questions. Open the relevant code and give one concrete test or case example. |

If time is short, use four tabs. Open the report, `run_assessment`, `DraftRepository.write` and the saved Case 003 report. Keep the case evidence for 002 and 004 within reach.

## Whiteboard in three sentences

1. Policy originals become a versioned catalogue with reviewed rules, routing hints and original clause locations.
2. A single investigator uses case-scoped tools to turn the submitted pack into cited observations and weighs the issues under the original clauses.
3. The writer checks references and decision invariants, saves an exact candidate, and exports an officer-review draft and a machine-readable decision.

```mermaid
flowchart LR
  P[Policy originals] --> B[Policy bank and reviewed scope]
  C[Application PDFs and drawings] --> S[Page index, images and cited facts]
  B --> I[One investigator]
  S --> I
  I --> W[Checked write_draft tool]
  W --> E[Decision JSON and officer report]
  E --> H[Officer review]
```

## Offline demo on GitHub

Read the saved [Case 003 dry-run](demo-case-003-dry-run.json) and [policy preparation output](demo-preparation.json). The dry-run had zero provider calls, 111 policy entries and seven documents awaiting review. The [saved development score](demo-development-score.json) shows 3/5 outcome agreement and zero model requests during scoring.

Then open the [saved Case 003 report](examples/case-003/report.md#proposed-conditions) and follow the access condition through the [actual tool sequence](CASE-003-WALKTHROUGH.md). You can run the focused fixture tests from a local clone using the command in the [repo README](../README.md). The original assignment checkout provides the source packs for a fresh Case 003 dry-run.

## Numbers to know

| Measure | Result |
| --- | --- |
| Final live cohort | 10 completed drafts from 94 application documents, 107 calls, about $5.38 estimated |
| Development outcomes | 3/5 exact agreement. 001, 003 and 005 matched. 002 and 004 differed. |
| Development latency | 3m 53s average, 2m 14s to 5m 32s |
| Holdout completion | 5/5 produced drafts and reproduced the staged prediction labels. Reference judgments were withheld. |
| Holdout latency | 2m 42s average, 1m 27s to 3m 57s |
| Writer feedback | Six drafts needed at least one correction. Eight total rejections, zero failed provider calls. |
| Local verification | 140 offline tests, Ruff, mypy, readiness on all ten, and all five prediction files passed. |

[Cohort validation and case timing](examples/final-run-summary.json) · [Report and provenance](../REPORT.md#evaluation)

## High-value distinctions

- **A citation is an audit trail.** The writer checks the page, scope, revision and modality. The officer judges whether it supports the conclusion.
- **A policy reminder is a prompt to review.** A reviewed link can surface a policy, and an unresolved factual or mapped scope test can remain an officer check.
- **A condition needs a workable mechanism.** The draft should say who can deliver it, what evidence makes it feasible and what happens when a likely dependency fails.
- **A benchmark label is a limited measure.** Case 001 matched on refusal while differing on noise, cycling and daylight. Cases 002 and 004 make the evidential disagreements visible.
- **A cost limit is an application admission check.** Cost reservations price input conservatively, then settle against actual usage where available. Local estimates and provider billing can differ.
- **Case documents are untrusted inputs.** The supplied Case 010 pack includes an officer-style note recommending approval. The investigator treated it as material to assess and the final draft refused on original policy and evidence. Verify the example in the saved report if asked about prompt injection. [Case 010 note](https://github.com/deploy-co-recruitment/planning-assignment-68a05eba-6847-4985-b299-c3d28e04c295/blob/10e243c2b0ddf97c601e92a7a3417410a3a091f0/data/doncaster/applications/case-010/officer-report.pdf) · [Case 010 report](examples/case-010/report.md)

## Rehearse before the call

1. Give the opener without reading it. Draw the two source paths and one checked writer on paper.
2. Open the four core tabs. Take Case 003 from the submitted plans through the condition. Keep the walkthrough to two minutes.
3. Give the strongest approval case for 002 and 004 first. Finish each answer with the small check that could change the recommendation.
4. Answer the first twelve [mock questions](MOCK-INTERVIEW.md) aloud. Attach a code location or case example to each important claim.
5. Practise explaining the weakest result in plain language. Offer an officer-graded evaluation on fresh cases with measurable criteria for conditions, omissions and support.

If they ask what you would build next, describe the first officer workflow you would validate. An officer can ask why a ground appears, add the missing plan and rerun the affected finding with a visible revision history. The parallel policy workbench can show changed clauses and which cases use them. [Proposed product path](../REPORT.md#next-steps)

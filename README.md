# Planning code study

My private study copy of the Doncaster planning decision-support prototype. The implementation comes from submitted commit `10e243c2`. [Original submission](https://github.com/deploy-co-recruitment/planning-assignment-68a05eba-6847-4985-b299-c3d28e04c295/pull/1)

## Start studying

1. [Start here](study/START-HERE.md) for the interview opener and timed walkthrough.
2. [Follow Case 003](study/CASE-003-WALKTHROUGH.md) through its actual tool calls, evidence, condition and saved decision.
3. [Explore the code map](study/CODE-MAP.md) for the design decisions, alternatives and code links.
4. [Review the ten cases](study/CASES.md), including the evidence and approval arguments for 002 and 004.
5. [Practise the 32 mock questions](study/MOCK-INTERVIEW.md) and answer each aloud.

## Read the submission

- [Submitted report](REPORT.md) covers the method, evaluation, limitations and use of AI.
- [Implementation](src/planning/) includes the CLI, policy preparation, source tools, investigator and checked writer.
- [Tests](tests/) exercise the source and decision contracts.
- [Five submitted predictions](predictions/) and [ten-case run summary](study/examples/final-run-summary.json) show the recorded outputs.
- [Original README](SUBMISSION-README.md) records the assignment and its original run instructions.

## Run a small exercise locally

With Python and uv available, run these checks from the study checkout. They use local fixtures and make zero provider calls.

```bash
uv sync --locked
uv run --locked --offline pytest -q \
  tests/test_planning_officer.py::test_cold_start_ignores_previous_case_evidence_and_retains_accounting \
  tests/test_planning_officer.py::test_default_writer_retains_pending_designation_as_an_officer_check \
  tests/test_planning_officer.py::test_sdk_investigator_reads_records_and_exports_exact_tool_revision
uv run --locked --offline python scripts/validate_submission.py
```

The saved [dry-run example](study/demo-case-003-dry-run.json) and [evaluation output](study/demo-development-score.json) can be read directly on GitHub. A fresh assessment against the real case packs uses the original assignment checkout. Links to the source PDFs and reference decisions point to the submitted commit in that repository. The study examples contain readable drafts and compact run summaries. [Source notices](data/LICENSING.md)

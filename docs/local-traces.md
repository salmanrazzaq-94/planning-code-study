# Local run records

Each case writes to `runtime/planning/runs/<run-id>/`:

- `trace.json`: SDK spans plus the run's locally recorded model requests, responses, usage and errors. Source and tool content is retained. No trace exporter or dashboard URL is configured.
- `candidates/candidate-001.json`: immutable, source-checked candidate saved by the investigator's `write_draft` tool.
- `assessment.json`, `report.md`, `decision.json`: exported after the investigator saves a valid candidate. The assessment records the evidence and decision judgments. The decision remains a draft for officer review.

`runtime/planning/planning.sqlite3` preserves model calls, costs, source observations and tool events, including failed runs. Input image pixels live in the local image cache and original PDFs; recorded request placeholders identify them by hash instead of repeatedly copying pixels into SQLite. SDK tool spans also retain their returned content.

The OpenAI model receives the inference request needed to assess the case. Traces are saved locally and are not uploaded to a tracing service. Development references enter only post-generation evaluation.

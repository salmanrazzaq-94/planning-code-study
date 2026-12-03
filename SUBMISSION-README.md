# Augmented planning decision-making

Thank you for taking the time to complete this assignment. As a guide, we suggest setting aside 3 hours or more to complete the assessment.

For questions or emails about your submission, contact [recruitment@deploy.co](mailto:recruitment@deploy.co). Please do not email galahad@deploy.co.

## The Task

Create a decision-support tool that can produce draft decisions on applications for Doncaster Council planning officers. The aim is to reduce the time required to assess housing planning applications from the current average of eight weeks to hours while helping officers make faster, well-supported decisions. In practice this should mean the creation of a system that can produce outcomes in less than 15 minutes.

The tool must support two outcomes:

- `Approve with conditions`, with the conditions stated
- `Refuse`, with the reasons for refusal stated

## Deliverables

Your PR submission must include:

1. Your completed decision-support tool and any other codebase changes needed to run it.
   > Method, code quality and structure will be evaluated.
2. A completed JSON prediction for each of the five holdout cases (`case-006` to `case-010`) in the root-level `predictions` directory.
3. A report write-up of your method, findings and shortcomings
    - Please explain your choice of method for this task.
    - Please include an honest assessment of your system's strengths and limitations.
    - **You don't have to implement all your ideas, but do communicate them to us.** What would you do if you had more time?

The prediction files are part of the required deliverable. They must use the same `decision`, `reasons`, and `conditions` structure as the expected decision JSON files supplied in `data/doncaster/decisions`. See [Data layout](#data-layout) for the required filenames and format.

> We do not expect you to implement a UI, but we do expect you to think about how your tool could be used in practice.

### Additional Human Workflow Context

- There are national UK policy guidelines and local council policy guidelines which must be applied to the application.
- Planning officers review the submitted application pack in its entirety, and may make multiple lookups to different relevant policies considering the facts of the case.
- Planning officers need to reason across all types of provided policy materials including policy guidance, diagrams & measurements to be able to make a decision.
- Understanding which policy section(s) have been relevant to the decision is important for audit and transparency.



## What we provide

The repository contains boilerplate intended to help you get started:

1. A parser that extracts text and images from PDFs
2. A simple evaluator
3. Geospatial tools
4. Supporting data:
   - National policy documents
   - Local policy documents
   - Sample planning applications
   - Expected decisions for the development cases
5. A local setup command for a restricted API key with a small credit balance to access models available through OpenRouter.

You may change the application code and boilerplate to suit your solution, except for the supplied submission files listed in [GitHub Actions use](#github-actions-use). You are also free to use any LLM of your choice for this task.

## Getting started

### Prerequisites

- Python 3.12 or later
- [`uv`](https://docs.astral.sh/uv/getting-started/installation/) for Python environment and dependency management

### Setup

To inspect the prototype without provider credentials, start with the
[dry run](#inspect-a-case-without-an-api-key). Use the setup below to configure
the supplied OpenRouter key for live assessments.

1. Clone this repository.
2. [Install `uv`](https://docs.astral.sh/uv/getting-started/installation/) for macOS, Windows, or Linux.
3. From the repository root, run:

   ```bash
   uv run --locked assignment-setup
   ```

4. Enter the passphrase from your recruitment email.

This installs the locked project dependencies and creates a local `.env` file containing your restricted OpenRouter API key. The key is not displayed and the setup does not contact OpenAI DeployCo.

Keep the passphrase and `.env` private. Never commit `.env`. If setup fails, contact the recruitment team.

To check this key's remaining time and spend:

```bash
uv run --locked assignment-status
```

### Using the API key

OpenRouter uses an OpenAI-compatible API. Load `.env` and pass its values to the OpenAI client:

```python
import os

from dotenv import load_dotenv
from openai import AsyncOpenAI

load_dotenv()

client = AsyncOpenAI(
    api_key=os.environ["OPENROUTER_API_KEY"],
    base_url=os.environ["OPENROUTER_BASE_URL"],
)
```

### Run the planning prototype

#### Inspect a case without an API key

From the repository root, prepare the policy bank and inspect a case offline:

```bash
uv run --locked planning prepare-knowledge
uv run --locked planning assess case-001 --dry-run
```

The default preparation command verifies the shipped policy seed against the
originals and writes `runtime/planning/policy_knowledge.json`. The seed includes
one short, cited routing hint for each Local Plan policy and NPPF chapter. Every
case starts with these hints in its policy inventory so the investigator can
choose which original clauses to inspect. Use the same `--runtime` for
preparation and assessment.

The dry run lists the policy count, missing document reviews and estimated
payload sizes. It reports zero paid calls. For completed examples, read the
[case 006 approval](predictions/case-006-prediction.json) and
[case 007 refusal](predictions/case-007-prediction.json) alongside the
[case findings and officer checks](REPORT.md#case-findings-and-officer-checks).

#### Generate and inspect a draft

The recorded development and holdout runs used GPT-6.2 Sol through the OpenAI
API. Set `OPENAI_API_KEY` in your environment and use the same configuration
to generate and evaluate one development case.

```bash
uv run --locked planning assess case-001 --live --evaluate --model gpt-6.2-sol --reasoning-effort medium
```

To use the supplied OpenRouter credentials, run `uv run --locked assignment-setup`
and select `--model openai/gpt-6.2-sol`. Offline tests cover the OpenRouter
configuration.

Each case has a $5 spending allowance and a ten-minute deadline. The CLI prints
the decision and run ID. Open the corresponding
`runtime/planning/runs/<run-id>/report.md` to inspect reasons, conditions, source
references and points for the officer to verify. The investigator weighs the
merits and produces a source-checked draft. See [local run records](docs/local-traces.md)
for the assessment, exact decision export, and trace files.

Compare one or more saved drafts with the supplied reference decisions offline.
Replace `RUN_ID` with the run printed by `assess`.

```bash
uv run --offline --locked planning evaluate runtime/planning/runs/RUN_ID/assessment.json
```

The command reports exact outcome agreement where a reference exists, reason
and condition counts, and a summary of the cited fact ledger when present. It
requires zero model requests. See [the report](REPORT.md) for the development
evaluation and its limits.

#### Follow the implementation

- [CLI](src/planning/cli.py) prepares the policy bank and starts an assessment.
  [Officer workflow](src/planning/officer.py) runs the investigator and checks
  drafts before export.
- [Case evidence tools](src/planning/investigation.py) expose original pages
  and render drawings. [Knowledge records](src/planning/knowledge.py) preserve
  typed facts, source versions and citations.
- [Applicability rules](src/planning/applicability.py) apply reviewed scope
  conditions and surface relevant policies for the investigator to check.
- [SDK integration](src/planning/sdk.py) records local traces and applies the
  request limits. [Reporting](src/planning/reporting.py) and
  [evaluation](src/planning/evaluation.py) handle saved outputs and reference
  comparisons.

#### Maintain the policy catalogue

To rebuild the full working catalogue with the seed absent, start with the
supplied policy PDFs, registered supplemental originals and reviewed files in
`config/`:

```bash
uv run --locked planning prepare-knowledge --rebuild --runtime runtime/rebuilt
uv run --locked planning assess case-002 --dry-run --runtime runtime/rebuilt
```

The rebuild extracts the policy headings and page windows for the supplied
Doncaster Local Plan and NPPF, indexes the other sources as references, and reapplies
the exact source-reviewed rules and evidence bindings in the repository. It
requires no model, case application, or reference decision. It regenerates the
working inventory and source links, including appendices and incorporated
standards. Historical free-text seed summaries are replaced by heading or
source-based descriptions. The heading extraction targets the formats in the
assignment. An edition with a changed layout needs the layout check updated and
its reviewed rules checked against the new source.

To author fresh routing hints and fact-to-policy review suggestions, opt into
the model pass after configuring a provider.

```bash
uv run --locked planning prepare-knowledge --rebuild --live --runtime runtime/authored
```

The author receives the original policy clauses and the shared fact dictionary.
It drafts notes for 73 Local Plan policies and 17 national framework chapters.
The 21 supporting reference records remain available in the catalogue. A
suggestion identifies a fact and cites the clause that makes it worth reviewing.
The default build continues to use the shipped seed and reviewed reminders.
On an authored bank, reviewed filters take precedence over draft suggestions
for the same fact type. Reviewed rules control automatic scope exclusions.
Policy authoring uses the existing request and spending controls and honours
the local paid-run lock.

The run writes `policy-author-output.json`. Rebuild from the same originals and
replay that file locally to reproduce the authored catalogue without model calls.

```bash
uv run --locked planning prepare-knowledge --rebuild \
  --author-output runtime/authored/policy-author-output.json --runtime runtime/replayed
```

For Policy 10, the writer leaves an officer check when a finding relies on an
unverified Residential Policy Area designation. To admit a verified council
source for this check, record its `case_id`, page `source_id` and `sha256` in
`case_designation_sources` in the supplemental source configuration. The cited
page text must identify the site and designation in the current document version.

### Data layout

The `data` directory mirrors the planning-decision task:

- `data/national_policy`: national planning policy and legislation
- `data/local_policy`: local planning policy and guidance
- `data/doncaster/applications`: sample planning applications, grouped by `case-###` identifier; each case contains documents in several formats and layouts
- `data/doncaster/decisions`: expected decisions in JSON format for cases where the real outcome is provided
- `predictions`: completed draft decisions for the five holdout cases

The policy PDFs are official source documents. Their licensing and attribution details are recorded in [`data/LICENSING.md`](data/LICENSING.md).

The sample application packages are inspired by real planning scenarios. Identifying details and case characteristics in the supplied sample documents are fictional.

Cases `case-006` to `case-010` are holdout cases. Their correct decisions are not included in this repository. For these cases, generate your own prediction files in the root-level `predictions` directory:

- `predictions/case-006-prediction.json`
- `predictions/case-007-prediction.json`
- `predictions/case-008-prediction.json`
- `predictions/case-009-prediction.json`
- `predictions/case-010-prediction.json`

Each prediction must be valid JSON with the same structure as the expected decisions in `data/doncaster/decisions`:

```json
{
  "decision": "approve",
  "reasons": [
    "Explain the policy and evidence basis for the recommendation."
  ],
  "conditions": [
    "State each proposed condition for an approval."
  ]
}
```

Set `decision` to either `"approve"` or `"refuse"`. Use an empty `conditions` array for a refusal. We will compare these predictions with the real outcomes after submission.

Before submitting, validate the prediction files from the repository root:

```bash
uv run python scripts/validate_submission.py
```

The validator checks that all five required JSON files exist, use exactly the expected fields, contain a valid decision and non-empty reasons, and include conditions for approvals only. The same validation runs automatically when you open or update a pull request to `main`.

### PDF parser

The PDF parser is in `src/parser`.

To parse every PDF under `data`, run:

```bash
uv run parser
```

The command writes extracted JSON under `data/extracted` and preserves the source directory structure.

#### Document data model

Each extracted PDF becomes a `PdfDocument` containing:

- `PdfPage`: one object per page
- `PdfTextBlock`: extracted text for a page
- `PdfImageBlock`: extracted image data for a page

The following helpers return content in document order:

```python
texts = doc.get_texts()  # list[str]
images = doc.get_images()  # list[bytes]
```

### Geospatial tools

The geospatial tools in [`src/tools`](src/tools) provide a deterministic lookup
from the fictional postcodes in the supplied applications to relevant planning
features, including flood-risk zones, conservation areas, green belt, and
heritage constraints.

For simplicity in this time-boxed task, the postcode-to-feature mappings are
hardcoded rather than retrieved from external geospatial services. The lookup is
therefore limited to the supplied assignment cases and must not be treated as
authoritative planning data. Unknown postcodes are reported explicitly instead
of being treated as locations with no constraints.

```python
from tools.geospatial import postcode_lookup

constraints = postcode_lookup("ZZ46 0BG")
```

See the [geospatial tools README](src/tools/README.md) for the response schema,
examples, limitations, etc.

### Simple evaluator

The simple evaluator is in `src/evaluator`. It provides a starting point for assessing decision accuracy and reasoning alignment.

## GitHub Actions use

Use GitHub Actions only for the supplied **Validate submission** check when your completed work is ready to submit. The check runs automatically when you open or update your submission pull request to `main`. It validates the required prediction files; it does not run your application's test suite. You do not need to add a workflow or configure CI.

- Run development tests, experiments and your application on your own machine.
- Do not create new GitHub Actions or workflows, or add CI jobs.
- Do not modify the supplied `.github/workflows/validate-submission.yml`, `scripts/validate_submission.py` or `scripts/create_submission.sh` files.
- Do not use GitHub Actions to run models, process assignment data or perform other development work.

Use GitHub Actions only to run the supplied **Validate submission** check. If a problem with GitHub Actions prevents submission, contact the recruitment team before rerunning the workflow.

## Submission

Submit your completed work as **one clean pull request**. Only one submission is accepted.

When you are ready to submit:

1. Complete your solution, all five prediction files and `REPORT.md`.
2. Review your changes and remove temporary files, credentials and anything unrelated to your solution.
3. From the repository root, run the submission script:

   ```bash
   sh scripts/create_submission.sh
   ```

   This validates your predictions and creates a `SUBMISSION_READY` file.
4. Commit and push all of your completed work, including `SUBMISSION_READY`, to one branch.

Create or use one pull request with the following details:

- **Base branch:** `main`
- **Title:** `Submission` — exactly as written
- **Status:** Ready for review, not draft

**Your assessment is submitted when an open pull request contains `SUBMISSION_READY`.** You can create the pull request before or after pushing the file. The version of your work at that point is final; later pushes will not update your submission.

Complete the checklist in the pull request description and wait for the **Validate submission** check to pass.

Do not merge or close the pull request.

## Use of AI tools

Please disclose whether you used AI tools to generate code or support any other part of your submission, and explain how and where you used them. AI-powered IDEs and coding assistants are acceptable; you remain responsible for understanding and owning the submitted work.

You may include any agent instruction files that you created or used.

As in professional work, follow these principles:

- Make sure you understand any code before including it; you may be asked to explain it.
- Do not submit code that you do not understand.
- You are responsible for the behaviour, quality, and stability of your solution.
- AI-generated code can support, but not replace, your understanding and ownership.

### GitHub Actions usage

Run development checks, model experiments, and long-running workloads locally. Keep GitHub Actions workflows lightweight and avoid redundant runs. If you use coding agents or parallel subagents, ensure they do not repeatedly push to multiple branches or trigger unnecessary workflows; you are responsible for their Actions usage.

### Disclaimer

This assignment is representative of the kinds of problems OpenAI DeployCo. works on, but it is a standalone recruitment exercise rather than a real client, council, or government project.

OpenAI DeployCo. is not affiliated with, acting on behalf of, or endorsed by the UK Government, City of Doncaster Council, or any other public-sector body referenced in this repository. Public-sector documents are included solely to provide realistic context, subject to the terms described in [`data/LICENSING.md`](data/LICENSING.md). Any assessments, recommendations, or decisions generated during the exercise are illustrative and must not be treated as official planning advice or decisions.

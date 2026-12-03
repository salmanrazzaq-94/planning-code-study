# Code map and technical decisions

This is the implementation at `10e243c2`. Follow the bold entry points when sharing your screen. The rest of the map is for questions.

## Design decisions and the alternatives

| Decision | Why I chose it | When I would revisit it |
| --- | --- | --- |
| One investigator with tools | A policy exception can lead back to a drawing, and new case evidence can reopen policy selection. One session keeps the planning balance and source reads coherent. | Separate extraction or applicability stages would make coverage and latency easier to diagnose. Test them against specific omissions on the same cases. |
| Compact inventory and on-demand originals | The full catalogue stays visible for screening. Selective reading keeps the important original passages accessible within a tool loop. | A whole-pack prompt is a simple quality baseline. Measure its evidence coverage, context cost and decision quality alongside this workflow. |
| Targeted source review and typed facts | A rule can route a case with explicit criteria, and the ledger can express uncertainty. Cross-cutting concerns stay visible across proposal types. | A broad policy tree can encode strong scope constraints if maintained by policy staff. Test the recall cost before adding exclusions. |
| Shared case ledger | The same occupancy or access evidence can support multiple policies. Revision, subject and measurement basis remain visible. | Reusing prior structured extraction would reduce recurring cost. It needs a credible dependency and invalidation model for amended evidence. |
| SQLite FTS5 and portable JSON | The assignment corpus fits a local index and a reusable bank. Lexical search can find exact policy and drawing terms without a remote index. | Add literal search for demonstrated revision misses. Test hybrid retrieval if paraphrase misses remain material. |
| A checked write and one planning skill | Mechanical checks constrain what the tool saves. The investigator weighs relevance, proportionality and which controls are feasible. | An independent reviewer can test conclusions. Evaluate false holds and substantive corrections before adding an extra call to every case. |
| Bounded live use and local traces | One configured model and scoped calls simplify attribution. Actual retries, costs and evidence remain inspectable. | A shared service would need durable jobs, tenant access controls, contractually governed inference and provider-side accounting. |
| A prototype CLI with structured outputs | A working decision pipeline and reproducible validation were the assignment deliverables. The report and JSON show the intended officer workflow. | Pilot a conversational workspace and policy workbench around evidence correction, policy publishing and affected finding review. |

## 1. From the CLI to evidence

| Component | What to explain |
| --- | --- |
| Entry points | `planning` is a Typer CLI. The supplied assignment setup and status entry points remain in the package. The three relevant commands are `prepare-knowledge`, `assess` and `evaluate`. [Scripts in pyproject](../pyproject.toml#L36) · [CLI](../src/planning/cli.py#L37) |
| **`assess`** | It creates a local runtime, ingests the case, loads and validates the policy bank, and starts with an empty ledger. Default assessment and `--dry-run` both exit before provider construction. Live assessment needs `--live`. The offline payload sizes describe available components. [CLI assessment](../src/planning/cli.py#L105) |
| Corpus | PyMuPDF reads physical pages of supplied policy and application PDFs. The index preserves page text and document SHA. Relative source path plus SHA forms a document ID. A replaced or removed original becomes inactive, while historical rows remain available for audit. The source loader checks that the resolved path stays in the supplied data folder. [Ingest](../src/planning/corpus.py#L42) |
| Store | SQLite holds documents, pages, a lexical FTS5 index, distillations, run records, events and calls. Source lookup checks active case or policy scope. A runtime lock serializes CLI writers sharing a directory. Separate runtimes can run independently. [Store schema](../src/planning/store.py#L57) · [Runtime lock](../src/planning/store.py#L18) |
| Images | A drawing-type filename or sparse text can require visual inspection. Images are rendered locally to bounded JPEGs and attached on demand. A plan fact should come from written dimensions or a visible feature. Geometry inferred by scaling is prohibited by the skill. [Image requirement](../src/planning/investigation.py#L85) · [Renderer](../src/planning/corpus.py#L157) |
| Search | SQLite BM25 ranks pages over up to 16 sanitized, quoted words joined with OR. It defaults to eight results. `_search` then opens the full selected pages through the same scoped evidence path. The returned excerpt field in the store is a preview. The visible tool uses page IDs to get originals. [FTS query](../src/planning/store.py#L158) · [Tool](../src/planning/investigation.py#L323) |
| Exact references | `T` and `V` handles point to text spans and images actually supplied during the run. Code materializes the original quote and rejects an unknown handle or wrong modality. A policy citation must overlap the right operative window when policies share a page. [Source spans](../src/planning/sources.py#L13) · [Policy window check](../src/planning/sources.py#L94) |

**Why FTS and page tools?** Policy references, drawing numbers and consultee terminology are a good fit for lexical search at this scale. The model also gets the full policy inventory for discovery. Search supplements the page tools. Its ranked results are an evidence retrieval mechanism with limited recall.

## 2. Two knowledge layers

| Component | What it owns |
| --- | --- |
| `PolicyKnowledge` | Versioned policy records, source manifest, sections and shared fact definitions. A compact record initially shows the key, title, role and navigation hint. Operative clauses and supporting material are available through inspect. [Policy contracts](../src/planning/knowledge.py#L31) |
| Shipped seed | 111 records across 73 Local Plan policies, 17 NPPF chapters and 21 supporting records. There are 90 cited policy hints and 13 source sections, including appendices and the incorporated housing space standard. The shipped bank can be assembled offline. [Seed](../artifacts/policy_seed.json) · [Assembly](../src/planning/knowledge.py#L389) |
| Catalogue rebuild | `prepare-knowledge --rebuild` derives canonical windows from original headings and keeps source-backed configuration. The offline rebuild supplies heading-derived briefs. Default preparation uses the shipped seed, which carries the 90 authored and cited hints. [Rebuild](../src/planning/policy_catalogue.py#L102) · [CLI options](../src/planning/cli.py#L37) |
| Optional authoring | `policy_author.py` proposes cited navigation lines and fact-to-policy hints for maintenance. Admission checks the exact target set, source windows and known facts. Reviewed filters take priority. The default assessment uses the shipped bank. [Authoring](../src/planning/policy_author.py#L70) · [Hint precedence](../src/planning/applicability.py#L382) |
| Reviewed scope | `applicability_bank.json` holds 99 configured reviews, including 22 conditional entries. Scope predicates distinguish true, false and unknown. `reviewed_selection` returns reviewed reference dispositions and evidenced exclusions. An eligible policy still requires a merits judgment. [Reviewed rules](../config/applicability_bank.json) · [Scope logic](../src/planning/applicability.py#L174) · [Selection](../src/planning/applicability.py#L337) |
| Fact-linked reminders | A relevant recorded fact can surface a missed policy. The return includes the fact IDs that triggered it. A reminder invites review and can survive in the officer checklist if the investigator did not use the policy. [Review candidates](../src/planning/applicability.py#L352) · [Writer follow-ups](../src/planning/officer.py#L337) |
| Fact dictionary | The assembled bank has 30 fact definitions. A fact has a shared definition, subject, scenario, value, unit, measurement basis, status, current source versions and extraction lineage. Its scope identity uses definition, subject, scenario, unit and basis. Its ID includes the observation payload and provenance. [Fact definitions](../config/fact_bank.json) · [Fact contract](../src/planning/knowledge.py#L89) |
| Case ledger | A single assessment starts cold. `record_observations` checks types, units, citations and scoped supersession, deduplicates identical observations and records conflicts. The store persists reviewed documents and facts for audit. A new assessment asks the model to inspect originals again. [Case contract](../src/planning/knowledge.py#L125) · [Cold start](../src/planning/knowledge.py#L275) · [Record tool](../src/planning/investigation.py#L336) |
| Cross-source bindings | The configuration admits and pins supplementary originals. Policy 45 can bring in the Nationally Described Space Standard. The corresponding clauses and visual standards travel with their source references. [Registered sources](../config/supplemental_sources.json) · [Evidence bindings](../config/assessment_bindings.json) · [Source prerequisites](../src/planning/investigation.py#L169) |

Only originals control interpretation. A source hash change invalidates the relevant version or alignment. Preservation of old rows serves the audit trail, and an application file disappearing is separate from a legal policy change. [Bank validation](../src/planning/knowledge.py#L340) · [File verification](../src/planning/corpus.py#L134)

### Routing example you can explain without reading the code

Case 007 changes a unit to a takeaway. A proposed `routing.activities` fact with `food_drink_use_change` can surface Local Plan Policy 24. The agent opens Policy 24(E), checks the ward prevalence against the national comparator, and reads the Public Health response. The reported 1.89 versus 0.96 outlets per 1,000 is compared on the stated basis. In Case 001, the food use below the proposed flat belongs to the existing-use evidence. The activity rule applies to the proposed use. [Policy 24 rule](../config/applicability_bank.json#L555) · [Public Health response](https://github.com/deploy-co-recruitment/planning-assignment-68a05eba-6847-4985-b299-c3d28e04c295/blob/10e243c2b0ddf97c601e92a7a3417410a3a091f0/data/doncaster/applications/case-007/consultation_reply_public_health.pdf)

The model can introduce a positive activity observation. The rule requires complete source-reviewed scope before a disjoint activity set can exclude a policy. The normal investigation tool sets its own `<run>:investigation` lineage. That distinction keeps a model's omission from proving absence. [Activity scope](../src/planning/applicability.py#L219) · [Fact lineage](../src/planning/investigation.py#L358)

### Mapped scope and a specific evidence obligation

- **Policy 10** uses the Residential Policy Area designation. A postcode is a screening fixture. A submitted assertion or nearby feature plus postcode does not settle the parcel's designation. An unknown map scope is returned as an officer check. If a draft mixes it with a governing policy in the same ground, the writer asks the investigator to separate it and keep the independently supported ground. [Designation test](../src/planning/applicability.py#L163) · [Writer at the decision boundary](../src/planning/officer.py#L223)
- **Policy 9(A)/(C)** has a deliberately specific evidence obligation. In an HMO case, scoped observations about the intended residents, shared facilities and whole-property accommodation matter. One private room and a bedroom count do not establish those requirements. Unknowns have to be resolved honestly. A conditional approval must link to an actual condition for the requirement and meet the feasibility prerequisites. The binding includes policy-specific code and proposed-use heuristics. [HMO obligations](../src/planning/officer.py#L46) · [Resolution rules](../src/planning/officer.py#L115) · [Regression](../tests/test_planning_review_regressions.py#L68)

## 3. One investigator and a checked write

**Start in `run_assessment`.** It pins case and policy snapshots, model settings and a hash of the planning skill. The initial input has a document/page manifest, full compact policy inventory, reviewed dispositions and fact definitions. Targets and evidence are fetched through local tools. One SDK session keeps related policy and site issues together. [Entry point](../src/planning/officer.py#L431) · [Initial input](../src/planning/officer.py#L465)

The model has five tools. They are `inspect_sources`, `search_sources`, `lookup_site_constraints`, `record_observations` and `write_draft`. The postcode tool requires the inspected case application form and binds the actual site postcode shown in that form to the case. Values from the supplied fixture flag topics to investigate. [Tool schemas](../src/planning/investigation.py#L112) · [Postcode scope](../src/planning/investigation.py#L266) · [SDK adapters](../src/planning/officer.py#L384)

**Open `DraftRepository.write` next.** Read it in this order.

1. Finalize the document review. Required images and all physical pages have to be supplied before the document counts as inspected.
2. Recompute reviewed scope from active facts and handle unresolved mapped predicates.
3. Check that findings have their own reasoning, cite an inspected governing policy and link to scoped case evidence. Any conditionable finding needs an explicit feasibility judgment and case citations supporting the condition.
4. Validate approval/refusal consistency, special evidence obligations, and the role of a reason or condition. Unaddressed candidate policies and other uncertainties can surface as officer checks.
5. Write an exclusive candidate file and return its ID. The SDK stops only when the tool returns the actual saved ID. Reload and hash that exact artifact, verify originals again, and then export.

[Writer](../src/planning/officer.py#L215) · [Candidate revision](../src/planning/officer.py#L350) · [Stop and export](../src/planning/officer.py#L451)

The **planning skill** is where reasoning guidance lives. It asks for the strongest case for approval, which evidence stands up, what a feasible condition secures and which material finding still has to be made. The final generic check asks who delivers the condition, when it must work and which space, route or service must be available. Case 003 shows that check in the saved condition. Code checks evidence linkage and structural consistency. The officer judges the merits. [Skill](../src/planning/skills/planning-assessment/v4.3.md#give-the-evidence-its-proper-weight) · [Case 003 finding](examples/case-003/report.md#is-the-facility-inclusive-despite-stair-only-access-upstairs)

### Output and failure contract

| Output | Meaning |
| --- | --- |
| `decision.json` | Required approve/refuse schema. Approvals carry conditions and refusals carry an empty conditions list. Favourable material findings can appear after the independent grounds in the refusal's reasoning. |
| `assessment.json` | Exact draft, issue dispositions, facts, citations, candidate hash, config, per-case usage and officer checks. |
| `report.md` | Human-facing reasons, conditions, issues and PDF page locations. Each accepted draft is marked for officer review. |
| `candidates/` and `trace.json` | Local versioned draft evidence and SDK call/tool journal, with failure context where available. |

[Decision invariant](../src/planning/models.py#L20) · [Formatting](../src/planning/reporting.py#L10) · [No accepted export on caught failure](../src/planning/officer.py#L497)

Validation errors go back to the agent within the same case run as writer feedback. The guard runs on each subsequent provider request. A run that cannot produce a valid candidate or preserve source integrity leaves an inspectable failure and no accepted decision export. This is a distinction between model tool continuations and provider retries.

## 4. Runtime, privacy and repeatability

- **Provider configuration.** OpenRouter and direct OpenAI share the guarded Responses adapter. The CLI defaults to `openai/gpt-6.2-sol` through OpenRouter at low reasoning. The measured cohort explicitly used direct `gpt-6.2-sol` at medium. Credential loading happens on the live path. The local marker blocks policy authoring in the CLI. Assessment admission in shipped code is the explicit `--live` flag. The one-use experiment permits were local operating practice. [Configuration](../src/planning/config.py#L29) · [CLI admission](../src/planning/cli.py#L48)
- **Spend and time.** The $5 limit and 600-second deadline are per case. Each provider call reserves the conservative full-context cost and the affordable output cap. Token sizing includes image overhead and unassumed cache savings. The reservation is settled against returned usage and retained as uncertain exposure on applicable failures. Both SDK and HTTP automatic retries are disabled. A remote provider may still bill in-flight work after local cancellation. [Limits](../src/planning/llm.py#L87) · [Guarded request](../src/planning/sdk.py#L108) · [Settlement](../src/planning/sdk.py#L181)
- **Stateless history.** Local SDK history is carried through each request with provider-side storage disabled through `store=False`. Repeat source reads can reuse handles, but prior context is still in history. Case 003 had 733,325 aggregate input tokens over ten calls, with 586,066 cached tokens, and an estimated $0.49 cost. These are aggregate usage and pricing estimates for that run. [Case 003 assessment](examples/case-003/assessment.json)
- **Local traces.** Traces and call data are written locally. SDK trace export is disabled. These files retain case content, and local SDK tool span outputs may include image data. Live model inference sends the required inputs to the provider. `store=False` is a request setting with a narrower meaning than an organizational retention guarantee. [Local tracing](../src/planning/sdk.py#L288) · [Trace docs](../docs/local-traces.md)
- **Isolation and threat model.** The model gets scoped tools and case documents are untrusted data. Document IDs, active snapshots, exact refs, write scope and output decisions are checked. Cited facts still depend on interpretation. Case 010 provides a real example of an officer-style document with an instruction to approve. Read the saved result before calling this a complete defence. [System instructions](../src/planning/sources.py#L78) · [Case 010 assessment](examples/case-010/report.md#does-the-evidence-justify-permission-notwithstanding-the-unresolved-findings)

## 5. Remaining files and verification map

| Area | Know where it lives |
| --- | --- |
| `logic.py` | Tri-state logic used by policy scope. A missing fact remains unknown through logical combinations. [Logic](../src/planning/logic.py) |
| `models.py` and `decision.py` | Shared strict records and the assignment's decision contract. [Records](../src/planning/models.py) · [Decision schema](../src/decision.py) |
| `evaluation.py` | Deterministic comparison of saved decisions to available development labels, counts and ledger summary. Semantic metrics are explicitly marked unrun in the measured results. [Evaluator](../src/planning/evaluation.py#L11) |
| `scripts/check_readiness.py` | End-to-end offline preparation and dry-run across ten cases. Fails on attempted model, credential, or network access from the inspected path. [Readiness script](../scripts/check_readiness.py) |
| `scripts/validate_submission.py` and GitHub workflow | The supplied validation checks the five prediction files' structure. Application correctness and pytest are separate local checks. [Validator](../scripts/validate_submission.py) · [Workflow](https://github.com/deploy-co-recruitment/planning-assignment-68a05eba-6847-4985-b299-c3d28e04c295/blob/10e243c2b0ddf97c601e92a7a3417410a3a091f0/.github/workflows/validate-submission.yml) |
| Core fixture tests | CLI and SDK tests simulate provider outputs and exercise actual source tools and the writer. Scope, versioning, conditions, output, and budget failures have targeted tests. [CLI end-to-end fixture](../tests/test_planning_sdk_cli.py#L66) · [Writer tests](../tests/test_planning_officer.py#L68) · [SDK tests](../tests/test_planning_sdk.py) |
| Bank and evidence tests | Rebuild, clause windows, fact conflicts, qualifier checks, generic reminders and HMO whole-property obligations. [Rebuild tests](../tests/test_planning_policy_rebuild.py) · [Source tools tests](../tests/test_planning_investigation.py) · [Regressions](../tests/test_planning_review_regressions.py) |
| Artifacts and lockfile | The apparent PR size is dominated by the 199,998-line pinned tokenizer vocabulary for offline admission estimates. The prepared policy seed and reviewed configuration are data. The dependency graph is pinned in `uv.lock`. [Tokenizer provenance](../artifacts/tokenizers/README.md) · [Lockfile](../uv.lock) |

## Concrete limitations to own

- The writer validates references and consistency. It can accept a well-formed argument that overstates a cited document or gives an issue the wrong weight.
- Some routing facts may be missed or recorded under inconsistent scope. Subject and measurement basis are strings. Unit aliases can pass type validation without merging fact identity. Explicit supersession checks scope and still depends on the investigator's reading of revision authority. Normalize identities and improve adjudication before production use. [Fact identity](../src/planning/knowledge.py#L125) · [Supersession](../src/planning/investigation.py#L49)
- The running observation tool requires a configured fact definition. An unexpected detail can still appear in a cited finding. The structured ledger has limited extensibility as shipped. [Fact admission](../src/planning/investigation.py#L349)
- Runtime cost controls are conservative estimates. An abrupt process kill can leave a partial local journal or export. A deployment needs authorization, retention, process fault handling and provider limits appropriate to council data.
- Some functionality is deliberately specialized. The HMO evidence binding is explicit for Policy 9. Review versioned policies and case-specific authority evidence before generalizing this into a larger rules platform.

[Back to the walkthrough](START-HERE.md) · [Mock questions](MOCK-INTERVIEW.md)

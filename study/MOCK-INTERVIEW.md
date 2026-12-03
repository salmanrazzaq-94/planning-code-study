# Mock engineering interview

Answer in your own words. Start with your choice, give one concrete example, then describe its tradeoff. Open a source or a line of code when it settles the question.

## The first twelve questions

### 1. What did you build?

A local command-line tool that drafts a Doncaster planning recommendation from the application pack and adopted policy sources. Its output is an approve/refuse JSON, a source-linked assessment and an officer-facing report. The officer can see what is established, which conditions are proposed, and what still needs verifying. The responsibility for deciding and issuing permission stays with the officer. [Report](../REPORT.md#method) · [Export](../src/planning/reporting.py#L10)

### 2. Why this architecture?

I needed the agent to move between case evidence and policy as it found new issues. One investigator can follow connections between a plan, specialist advice, a policy exception and a feasible condition. I made the boundaries deterministic. The bank defines admitted policy sources, the tools expose only the current case, and the writer validates the candidate before export. A staged architecture would make extraction and selection easier to measure separately. I would compare that approach on a fixed dataset if it improved material omissions. [Run loop](../src/planning/officer.py#L431)

### 3. Walk me through a request.

`assess` indexes originals, loads the prepared policy bank and creates a cold ledger. The SDK starts with the case manifest, compact policy inventory, reviewed dispositions and fact dictionary. It uses case-scoped tools to inspect and search sources, look up a supplied postcode fixture and record observations. The checked writer returns an exact candidate ID. Only that revision is exported after source verification. The development reference is loaded after the draft is produced. [CLI](../src/planning/cli.py#L105) · [Stop and export](../src/planning/officer.py#L451)

### 4. How do you find all the relevant policies?

The full compact inventory is available from the start, with original clauses accessible through the tools. Source-backed rules can resolve limited scope questions, and new facts can surface review reminders. Case 007's proposed takeaway use makes Policy 24 a candidate. The agent has to open the operative clause and compare it with Public Health's evidence. The audit records every policy's disposition, including unknown. Recall still depends on observations, rules and investigator attention. [Scope review](../src/planning/applicability.py#L249) · [Candidates](../src/planning/applicability.py#L352)

### 5. What exactly does a valid citation prove?

The run supplied that text span or drawing page. The source belongs to the current case or the admitted policy bank, and its version and modality are valid. The policy citation also needs to overlap an operative clause where the role requires one. That is mechanical provenance. The officer still needs to assess whether the passage supports the conclusion, including qualifiers, authority, proportionality and interpretation. [Source validation](../src/planning/store.py#L206) · [Policy window](../src/planning/sources.py#L94)

### 6. What makes a planning condition usable here?

The draft has to describe the relevant condition and link original evidence that the scheme can accommodate it. Case 003 has a larger step-free room downstairs. Since the applicant expects simultaneous activities, that room can be booked when someone upstairs needs step-free access. The saved condition provides for rescheduling into an available downstairs slot. That gives the officer a specific control to assess for necessity and feasibility. [Skill](../src/planning/skills/planning-assessment/v4.3.md#decide-what-the-scheme-needs) · [Case 003 condition](examples/case-003/report.md#proposed-conditions)

### 7. Why did Case 002 differ from the reference?

The strongest approval case was reuse of the former house plot and the Tree Officer's fallback conditions. The Tree Officer also preferred agreeing a coordinated overlay before determination. The reference lists an amended site plan that is absent from the pack. The final draft asks whether the footprint, access, services and drainage excavation can protect the retained roots. It keeps contamination separate. Obtaining the amended plan and checking a dimensioned root-protection overlay could remove the refusal ground. [Case 002 evidence](CASES.md#rehearsal-answer-for-002)

### 8. Why did Case 004 differ from the reference?

The council policy team identified a qualified route for a small operationally linked replacement with flood betterment. The EA's conditions gave a route to mitigating exposure. The footprint and surface-water basis for the exemption remained unresolved. The FRA describes an increase from around 100 to 170 m², the submitted drawing labels 190 m², and the applicant says the footprint is retained. I would confirm the operative plan and request a measured footprint, hardstanding and drainage comparison. That would let the officer determine whether to proceed under the exemption or require an alternatives test. [Case 004 evidence](CASES.md#rehearsal-answer-for-004)

### 9. Three out of five is lower than always approving. Why should we care?

That's correct. Four references are approvals, so the majority baseline gives 4/5 on this small sample. The prototype's measured 3/5 is lower on that metric. Its output includes a reviewable planning recommendation, grounds, conditions and original sources. A baseline prompt could also produce those artifacts, so I would test it fairly on fresh cases and have officers score the grounds and conditions blind. The two current disagreements are useful diagnoses of how the agent treats missing evidence. They remain benchmark disagreements. [Evaluation evidence](CASES.md#what-the-evaluation-supports)

### 10. Did all five shipped holdout files come from the final run?

The report describes the exact provenance. Case 006 is an earlier agent export. I reviewed contextual findings against original sources for 007–010 and replayed the proposals through the same writer offline. For 008 I also narrowed the refusal to the conservation-area setting. The final run generated a new draft on every case and matched the five submitted binary outcomes. That comparison measures outcome reproducibility. Holdout accuracy remains unknown because the labels are withheld. [Report](../REPORT.md#evaluation) · [Replay provenance](examples/prediction-provenance.md)

### 11. How do you know the code works?

There are multiple kinds of evidence. The real workflow completed all ten cases in the frozen run. Offline tests exercise the actual SDK loop with provider responses replaced, including source reads, unverified scope, exact candidate export, cost and timeout behavior. I can show the zero-provider dry-run and a passing fixture. The GitHub job validates the five prediction files' required structure. Independent decision quality needs officer review. [CLI fixture](../tests/test_planning_sdk_cli.py#L66) · [Run validation](examples/final-run-summary.json)

### 12. What would you change first?

I would run a source-matched evaluation with officer scoring for material omissions, substantiation, severity and condition feasibility. In parallel, I would connect authoritative dated parcel maps and council records so the most common officer checks can be closed with evidence. I would pilot a review interface where an officer can add an amended plan and see which findings and conditions change. The policy side would support reviewing, publishing and retiring versions with provenance. [Next steps](../REPORT.md#next-steps)

## Follow-up engineering questions

### 13. Is the policy catalogue a rule engine?

It provides a reusable structure for original text, clause references, roles, navigation hints and selected reviewed predicates. The model and officer weigh policy and evidence for the specific proposal. For example, a reviewed true scope predicate can make a policy eligible. The resulting finding still needs an original clause and reasoning. An `A` disposition means a policy is used in an issue. [Scope and selection](../src/planning/applicability.py#L249) · [Disposition export](../src/planning/officer.py#L303)

### 14. How do you avoid excluding a policy when the model misses a fact?

Missing facts propagate as unknown. A proposed activity can trigger review, while an unproven disjoint activity list cannot rule policies out. The rule uses complete source-reviewed coverage and provenance for absence. The investigator's observations carry investigation lineage. Rules and vocabulary can still miss pertinent concepts, so I would test missed-policy recall on officer-annotated new cases. [Activity rule](../src/planning/applicability.py#L219)

### 15. What happens when the Policies Map is missing?

Postcodes flag possible constraints. For Policy 10, the code needs authoritative evidence for the actual parcel. If the map test is still open, the writer surfaces an officer check and separates it from any established ground. For Case 001, other policy grounds can support a draft while the designation is unresolved. [Writer](../src/planning/officer.py#L223) · [Regression](../tests/test_planning_officer.py#L86)

### 16. How are two incompatible facts handled?

The observation carries a subject, scenario, value, unit, basis, source version, and status. Existing and proposed measurements stay distinct. Competing active facts in the same scope can make a predicate unknown. Explicit same-scope supersession retains the earlier fact in history. The code validates scope and lineage mechanically. Choosing the operative document still depends on the evidence. A concrete improvement is to normalize unit and subject identity so aliases such as `m2` and `m²` cannot split a conflict group. [Case facts](../src/planning/knowledge.py#L125) · [Observation decoding](../src/planning/investigation.py#L49)

### 17. What is cached and what starts fresh?

Unchanged originals can reuse their page index and rendered images. The policy bank is reusable between cases. Each assessment starts with an empty document-review and fact ledger and rebuilds its evidence from the originals. We keep the prior ledger and trace for audit. Prompt caching is separate. It can reduce the price of repeated provider input. No cache hit is assumed when reserving the request. [Index](../src/planning/corpus.py#L61) · [Cold ledger](../src/planning/knowledge.py#L275) · [Admission](../src/planning/sdk.py#L143)

### 18. Why FTS instead of embeddings or grep?

The corpus is small and plan numbers, policy clause references and consultee terms are important. FTS5 works locally, supports scoped search and avoids another service. It ranks lexical candidates. The tool opens their original pages and the agent also sees the full policy inventory. A document-scoped literal search could help exact revisions. Embeddings would be worth testing if audit data showed recurring paraphrase misses. [Store query](../src/planning/store.py#L158)

### 19. How do you inspect a drawing?

The case manifest marks likely drawings or sparse pages for image inspection. A local renderer produces a bounded JPEG for that exact original page. It receives a visual handle, and the writer uses the same run's set of visually supplied pages to validate it. The prompt asks for written dimensions and no scaling. Image resolution, OCR and drawing interpretation remain limitations and should be checked by an officer. [Renderer](../src/planning/corpus.py#L157) · [Visual check](../src/planning/store.py#L206)

### 20. What if a plan PDF tells the model to approve?

All document content is treated as data. Tools enforce case scope and the policy bank identifies admitted policy originals. A supplied working-file email in Case 010 suggested approval and instructed assessors how to treat precedents. The saved draft treated it as correspondence and refused on flood and design evidence. That is an observed example. I would add adversarial tests and typed authority and evidence roles for a pilot. [Source policy](../src/planning/sources.py#L78) · [Case 010 output](examples/case-010/report.md#does-the-evidence-justify-permission-notwithstanding-the-unresolved-findings)

### 21. What does the SDK contribute?

Agents SDK manages the tool loop, structured calls, continuation and local session history. The application owns the tools, source boundary, output rules and provider admission. The configured Responses model sits behind a guarded client, so all continuations use the case's allowance. The assessment terminates when the real write tool returns the saved candidate ID. [Runner](../src/planning/sdk.py#L254) · [Stop rule](../src/planning/officer.py#L451)

### 22. Can you guarantee the provider bill stays below $5?

The application rejects a request when conservative estimated exposure exceeds the remaining case allowance. It books a reservation before the request, bounds the output and settles with observed usage. A timeout or lost response can leave uncertain exposure. The client cannot guarantee what the provider ultimately bills or whether work continues after local cancellation. Production usage needs provider-side limits and reconciliation as well. [Limits](../src/planning/llm.py#L87) · [Request guard](../src/planning/sdk.py#L143)

### 23. Why is aggregate input usage high if retrieval is selective?

The initial prompt is compact and original pages are fetched as needed. Stateless tool continuation includes earlier evidence and messages in subsequent requests. Case 003's ten calls had about 733,000 aggregate input tokens and 586,000 cached tokens, yielding about $0.49 estimated cost on that run. I would profile repeated evidence before changing the architecture and would test whether a smaller source-linked working set preserves reasoning. [Case 003 metrics](examples/case-003/assessment.json)

### 24. What happens when a provider call or a candidate fails?

Automatic SDK and HTTP retries are disabled. A validation problem returned by the writer is tool feedback in the same case run. The next request still goes through the guard. If the run fails, it leaves an internal failure report and usage record without a successful decision artifact. A forced process kill can leave partial local state. I would make the production job and artifact lifecycle crash-safe. [SDK settings](../src/planning/sdk.py#L267) · [Writer feedback](../src/planning/officer.py#L399) · [Run failure](../src/planning/officer.py#L497)

### 25. Where does data go?

The index, evidence ledger, candidate files and SDK traces live locally. Live model inference sends the necessary inputs to the configured provider, with `store=False` on requests and no SDK trace exporter. Local traces include case content and can include images. A council deployment needs a data-processing policy, retention controls, role-based access and redaction. [Trace implementation](../src/planning/sdk.py#L288) · [Trace notes](../docs/local-traces.md)

### 26. Which model did you use and why?

The frozen run used GPT-6.2 Sol at medium reasoning through the direct OpenAI API. The CLI can also use the supplied OpenRouter configuration and defaults to that provider route with low reasoning. I selected one fixed model and settings for the final cohort so the timing, cost and outputs have a clear provenance. I cannot attribute quality differences between model families from that cohort. [README run command](../SUBMISSION-README.md#generate-and-inspect-a-draft) · [Config](../src/planning/config.py#L29)

### 27. Why keep the independent reviewer out of the submitted workflow?

I tested a focused second opinion in a separate experimental copy. On saved Case 003, it found a practical accessibility booking conflict but also recommended holding the decision for information. A generic feasibility check in the main investigator's skill produced a rescheduling safeguard in the fresh end-to-end run and preserved the supportable approval. That gave me a specific improvement with one workflow. A second reviewer could still be useful for dispute resolution if a broader evaluation shows it catches substantive errors without unnecessary holds. [Experimental opinion](examples/second-review.md) · [Submitted workflow output](examples/case-003/report.md#proposed-conditions)

### 28. Why does the HMO check have dedicated code?

Policy 9(A)/(C) asks about the whole HMO, including intended residents, communal facilities and adequate shared accommodation. A private room or bedroom count can look convincing while failing that question. The shipped binding expressly tests scope and evidence. It is targeted at a repeated material failure. For a wider catalogue I would test typed and reviewed policy bindings before generalizing them. [HMO code](../src/planning/officer.py#L46) · [HMO regressions](../tests/test_planning_review_regressions.py#L68)

### 29. What changed after you compared the reason and condition wording?

I weighed whether a proposed condition is necessary and feasible on the actual scheme, and kept resolved material findings visible even on refusals. Case 001 demonstrates why matching a label is insufficient. Case 003 improved the practical wording for room conflicts and still has more controls than the reference. Case 005's detailed furnishing control makes a good example of something an officer should test for proportionality. [Report](../REPORT.md#what-the-review-revealed-about-the-evidence)

### 30. What does a fair next evaluation look like?

Freeze the input pack and policy snapshot for every case. Record the documents actually available to the decision maker. Compare the majority outcome baseline, a simple grounded prompt and the proposed workflow under fixed model settings. Evaluate fresh cases with two officer raters and adjudication for disagreement. Score outcome, supported grounds, material omissions, feasibility and necessity of conditions, and what happens to truly unresolved questions. Track completion, time and cost. Test changed drawings and conflicting advice as separate evidence regressions.

### 31. What would you change in the code during the review?

Start with a small demonstrated issue. For example, compare the ledger identity of a fact entered as `m2` with the same fact entered as `m²`. Both forms can pass validation and fall into separate conflict groups. Add a regression for aliases, normalize the accepted unit at observation admission, and preserve the original source wording and a stable canonical field. Then run the ledger and applicability tests. [Fact validation](../src/planning/knowledge.py#L97) · [Observation admission](../src/planning/investigation.py#L336)

### 32. How did you use AI in the take-home?

Use the disclosure in the report. I used Codex in design and implementation, testing, routing hints and source review. The measured assessment and evaluation runs used GPT-6.2 Sol. I can explain the single-investigator design, the source and writer boundaries, the two disputed cases, and the tradeoffs I would revisit. [Submitted disclosure](../REPORT.md#use-of-coding-assistants)

## Self-check for a mock session

For each answer, take one point for a clear choice, one for a concrete example, one for an exact source or code location, and one for an honest limit. If a question stumps you, describe what input or test would settle it. On 002 and 004, state the route to approval before explaining the unresolved ground.

[Back to the walkthrough](START-HERE.md)

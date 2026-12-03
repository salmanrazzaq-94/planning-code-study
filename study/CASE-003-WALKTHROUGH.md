# Case 003 from the CLI to the draft

The submitted workflow considered the conversion of three upstairs flats into community meeting rooms for an existing centre. The final draft recommended approval with seven conditions and officer checks. This walkthrough follows the observed ten-call run `case-003-officer-e43a9875d2`. [Report](examples/case-003/report.md) · [Run summary](examples/case-003/assessment.json)

## Before the model starts

1. [`prepare-knowledge`](../src/planning/cli.py#L37) indexes policy originals and assembles a reusable bank. Case 003 receives a compact inventory of 111 records and can request the original clauses.
2. [`assess`](../src/planning/cli.py#L105) opens SQLite, [indexes the application pages](../src/planning/corpus.py#L61), loads the bank and [starts a cold ledger](../src/planning/knowledge.py#L275). Document identity includes the path and content hash. The page index can reuse an unchanged version, while prior observations remain in the audit history.
3. The [offline branch](../src/planning/cli.py#L127) returns readiness data before building the provider client. The [live investigator](../src/planning/officer.py#L431) receives seven documents, 17 page entries, 111 policy entries and 30 fact definitions. The SDK manages the tool loop. The application guards which sources it can read and which draft it can save.

The separation lets the agent reuse stable policy work while rebuilding case facts from the current application originals.

## The actual tool sequence

| Call | Tool | What happened and why it matters |
| --- | --- | --- |
| 1 | `inspect_sources` | Requested 14 text pages and three images. Original texts and inspected drawings receive handles that can later support exact citations. |
| 2 | `lookup_site_constraints` | Used a handle from the application form to ground the postcode. The fixture flagged flood risk. Official parcel mapping remained an officer check. |
| 3–7 | `inspect_sources`, `search_sources` | Opened 18 policy and guidance entries and pursued four targeted searches. The agent examined community facility policy, design, flood change-of-use provisions and commencement timing. |
| 8 | `record_observations` | Accepted 21 facts and recorded all seven documents as reviewed. It surfaced reminders for L16, L44 and N15. |
| 9 | `inspect_sources` | Opened the three suggested policies and a legislative reference. Opening a policy gives the investigator material to assess. |
| 10 | `write_draft` | Proposed approval and eight findings. Python validated the source-linked proposal and returned the exact candidate ID. |

[Tool definitions](../src/planning/investigation.py#L112) · [Fact recording](../src/planning/investigation.py#L336) · [Write tool](../src/planning/officer.py#L399)

## Follow one fact into a condition

The ledger distinguishes **152.9 m²** of reported gross area changing use, **about 50 m²** of upstairs meeting space and **about 100 m²** in the existing downstairs meeting room. All three use the same floor-area definition with different subjects or measurement bases. This is why a fact includes its subject, scenario, unit, basis, status and source versions. [Case fact contract](../src/planning/knowledge.py#L125)

The drawing evidence supports two relevant facts. The upstairs room has stair-only access. The larger downstairs room has step-free access and an accessible WC. The supporting statement envisages simultaneous activities, so the two bookings can compete. The condition requires the activity to use the step-free room or move to a time when it is available. This is the safeguard to point to during the review. [Case 003 condition](examples/case-003/report.md#proposed-conditions) · [Generic feasibility guidance](../src/planning/skills/planning-assessment/v4.3.md#decide-what-the-scheme-needs)

The writer checks that each proposed condition is tied to original case evidence and governing policy citations. Policy 10 illustrates a separate kind of check. The parcel designation remained unknown, so the writer converted the isolated scope finding into a Policies Map officer check. Seven substantive findings reached the saved candidate. The officer still has to confirm the site, mapped constraints and the necessity of each condition. [Writer checks](../src/planning/officer.py#L215) · [Condition evidence checks](../src/planning/officer.py#L264)

## From candidate to output

The writer saved `candidate-001-92291f9d6c82`. The SDK stops when the save tool returns the actual candidate ID. The application reloads that revision, checks the source versions, and writes the machine-readable decision, assessment and human-readable report. Reference evaluation reads the known outcome after the candidate is fixed. Case 003 matched on approval. The draft had seven conditions and the reference had two, so proportionality remains a useful review question. The run took 2m 14s and an estimated $0.49. [Save and stop rule](../src/planning/officer.py#L350) · [Export path](../src/planning/officer.py#L474)

## Practise explaining it aloud

**Question.** Case 003 has already run. I replace the proposed floor-plan PDF with an amended file under the same filename, then run `assess --dry-run` in the same runtime. What happens to the drawing's identity, old case facts, policy bank and provider calls?

<details>
<summary>Answer after you try it</summary>

The changed content hash gives the drawing a new document ID. Ingestion records the new active source version and retires the previous one from active retrieval. A fresh case ledger uses the current manifest and starts with empty observations. Earlier observations remain in the audit history. The shared policy bank is reusable if its sources and configuration still match. Dry-run returns before provider construction, so it makes zero provider calls.

[Document versioning](../src/planning/corpus.py#L61) · [Cold ledger](../src/planning/knowledge.py#L275) · [Dry-run branch](../src/planning/cli.py#L127)

</details>

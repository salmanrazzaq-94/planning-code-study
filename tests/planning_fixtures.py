"""Replace only the provider boundary; exercise actual orchestration and storage."""


def setup(tmp_path, case_id="case-001"):
    """Small original documents, one canonical policy and no cached document facts."""
    from planning.knowledge import PolicyKnowledge, PolicyRecord
    from planning.models import Citation
    from planning.store import Store

    store = Store(tmp_path / "planning.sqlite3")
    store.put_document("c", "case", case_id, "application.pdf", "case-v1", 1)
    store.put_page(
        "c",
        1,
        "Proposed dwelling. One parking space. Six bedrooms. The application concerns one building and includes no amended drawings.",
    )
    store.put_document("p", "policy", None, "policy.pdf", "policy-v1", 1)
    store.put_page("p", 1, "New dwellings must provide one parking space.")
    policy = PolicyRecord(
        key="L01",
        policy_id="policy",
        document_id="p",
        source_sha="policy-v1",
        reference="Policy 1",
        title="Parking",
        role="policy",
        brief="New dwelling parking",
        source_ids=["p:p1"],
        clauses=[
            Citation(
                source_id="p:p1", quote="New dwellings must provide one parking space."
            )
        ],
    )
    return store, PolicyKnowledge(
        source_manifest={"p": "policy-v1"}, records=[policy], fact_definitions={}
    )

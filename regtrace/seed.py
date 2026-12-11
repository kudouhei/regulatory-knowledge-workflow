"""Readable fixtures: a fictional fund manager's policy, not extracted law.

Edit these lists to learn the graph. External material is contextual only.
All controls, systems, evidence and change scenarios below are synthetic.
"""

from .models import Edge, Node, Passage, Scenario, Source

CSSF_URL = (
    "https://www.cssf.lu/en/2025/05/second-thematic-review-on-the-use-of-"
    "artificial-intelligence-in-the-luxembourg-financial-sector/"
)


def load_seed() -> tuple[list[Node], list[Edge], list[Scenario], list[Source], list[Passage]]:
    nodes = [
        Node(id="cssf-context", kind="source", label="CSSF / BCL AI review", version="2025-05-16",
             owner="Public source", source_url=CSSF_URL,
             provenance="Author-written summary of the linked CSSF release; checked 2026-12-11.",
             description="Context on AI governance in Luxembourg. This report is not an internal policy or a binding obligation mapping."),
        Node(id="policy-source", kind="source", label="AI knowledge policy", version="1.0",
             owner="Demo compliance lead", description="Fictional fund manager's internal rules for citations and human review. All policy changes in this demo are simulated."),
        Node(id="req-citation", kind="requirement", label="Traceable answers", version="1.0",
             owner="Demo compliance lead", description="Internal policy §2: preserve the source, section and version behind every answer."),
        Node(id="req-review", kind="requirement", label="Human decision", version="1.0",
             owner="Demo compliance lead", description="Internal policy §3: a human reviews a proposed reassessment plan before accepting or rejecting it."),
        Node(id="req-access", kind="requirement", label="Controlled access", version="1.0",
             owner="Demo security lead", description="Internal policy §4: customer documents require controlled access. Its implementation is a synthetic reference, not authentication in this app."),
        Node(id="model-runtime", kind="model", label="Answer model", version="demo-model-v1",
             owner="Demo AI engineer", description="A model dependency used to illustrate a change. No model is downloaded or called by the prototype."),
        Node(id="prompt-answer", kind="prompt", label="Answer instructions", version="prompt-v1",
             owner="Demo AI engineer", description="An answer prompt dependency used to illustrate citation regression after a prompt change."),
        Node(id="ctrl-citation", kind="control", label="Source traceability", version="1.0",
             owner="Demo AI engineer", description="Keep answers tied to retrieved passages and retain source metadata; abstain when no useful passage is found."),
        Node(id="ctrl-review", kind="control", label="Review gate", version="1.0",
             owner="Demo compliance lead", description="Persist a named human decision with rationale against the exact analysis snapshot."),
        Node(id="ctrl-access", kind="control", label="Document access", version="1.0",
             owner="Demo security lead", description="Independent reference control. A model change does not automatically invalidate an access review."),
        Node(id="sys-copilot", kind="system", label="Regulatory copilot", version="0.1",
             owner="Demo operations team", description="A fictional fund manager's knowledge workflow. The working app uses local extractive search."),
        Node(id="ev-citation", kind="evidence", label="Citation evaluation", version="sample-v1",
             owner="Demo AI engineer", description="Placeholder for a prior citation evaluation. An impact plan requests refreshed evidence; it does not run or fabricate a new evaluation."),
        Node(id="ev-review", kind="evidence", label="Review walkthrough", version="sample-v1",
             owner="Demo compliance lead", description="Synthetic record of a review-gate walkthrough. Recheck when the review policy changes."),
        Node(id="ev-access", kind="evidence", label="Access review", version="sample-v1",
             owner="Demo security lead", description="Synthetic independent access-review record. Preserved by model and prompt scenarios."),
    ]
    links = [
        ("cssf-context", "req-review", "context_for", "The CSSF review discusses human oversight; this is context, not a legal applicability decision."),
        ("policy-source", "req-citation", "defines", "Internal policy §2 defines the citation requirement."),
        ("policy-source", "req-review", "defines", "Internal policy §3 defines the reassessment review requirement."),
        ("policy-source", "req-access", "defines", "Internal policy §4 defines the independent access requirement."),
        # A scoped §2/§3 change starts at those requirements, not this whole document.
        ("req-citation", "ctrl-citation", "implemented_by", "Source traceability implements the internal citation requirement."),
        ("req-review", "ctrl-review", "implemented_by", "A persisted review gate implements the internal human-decision requirement."),
        ("req-access", "ctrl-access", "implemented_by", "Document access implements the independent access requirement."),
        ("model-runtime", "ctrl-citation", "affects", "Changing an answer model can change source use and citation behavior."),
        ("prompt-answer", "ctrl-citation", "affects", "Changing answer instructions can change citation behavior and abstention."),
        ("ctrl-citation", "sys-copilot", "protects", "The copilot relies on source traceability for inspectable answers."),
        ("ctrl-review", "sys-copilot", "protects", "The copilot's reassessment workflow relies on a human review gate."),
        ("ctrl-access", "sys-copilot", "protects", "The reference copilot also has an independent document-access control."),
        ("ctrl-citation", "ev-citation", "evidenced_by", "This prior citation evaluation supports only source traceability."),
        ("ctrl-review", "ev-review", "evidenced_by", "This walkthrough supports only the review gate."),
        ("ctrl-access", "ev-access", "evidenced_by", "This access review supports only document access."),
    ]
    edges = [Edge(id=f"edge-{i:02}", source=a, target=b, relation=r, rationale=why)
             for i, (a, b, r, why) in enumerate(links, 1)]
    scenarios = [
        Scenario(id="policy-update", title="Update the internal knowledge policy",
                 description="Simulated change to §2 and §3: add source-version recording and a written review rationale. §4 access rules stay unchanged. This is not a new CSSF rule.",
                 changed_node_ids=["req-citation", "req-review"], from_version="policy 1.0", to_version="policy 1.1 (proposed)"),
        Scenario(id="model-update", title="Replace the answer model",
                 description="Simulate changing the answer model. Inspect the citation control and its evidence without invalidating unrelated access evidence.",
                 changed_node_ids=["model-runtime"], from_version="demo-model-v1", to_version="demo-model-v2 (proposed)"),
        Scenario(id="prompt-update", title="Revise the answer instructions",
                 description="Simulate changing the prompt used for sourced answers. The review UI and document-access control are unchanged.",
                 changed_node_ids=["prompt-answer"], from_version="prompt-v1", to_version="prompt-v2 (proposed)"),
    ]
    sources = [
        Source(id="cssf-context", title="CSSF / BCL: second AI thematic review", kind="official_context",
               url=CSSF_URL, version="2025-05-16", description="Author-written contextual summary of an official release; survey data were collected in 2024. Not a current legal obligations catalogue."),
        Source(id="policy-source", title="Fictional fund manager: AI knowledge policy", kind="synthetic_internal_policy",
               version="1.0", description="Original sample policy written for this demo. Its requirements are internal rules, not statements of law."),
    ]
    passages = [
        Passage(id="P-01", source_id="policy-source", section="§2 · Traceable answers",
                text="Every substantive knowledge answer must retain its supporting passage, source title, section and version. If the knowledge base cannot support the request, the workflow must say that it cannot answer from the available sources.",
                node_ids=["req-citation", "ctrl-citation"], keywords=["citation", "citations", "traceability", "grounding", "answer", "abstention", "引用", "来源", "溯源", "回答"]),
        Passage(id="P-02", source_id="policy-source", section="§3 · Human review",
                text="A proposed reassessment plan remains pending until a reviewer records an approval or rejection and a written rationale. The decision must identify the analysis and graph version that were reviewed. Acceptance of a plan does not certify legal compliance or complete its recommended actions.",
                node_ids=["req-review", "ctrl-review"], keywords=["human", "review", "reviewer", "approval", "approve", "decision", "人工", "复核", "审批"]),
        Passage(id="P-03", source_id="policy-source", section="§4 · Document access",
                text="Customer documents require access controls appropriate to their sensitivity. An access-review record is independent of model and prompt evaluations. A model replacement alone does not require discarding unrelated access evidence. The prototype contains only public summaries and synthetic data; it does not implement enterprise identity.",
                node_ids=["req-access", "ctrl-access", "ev-access"], keywords=["access", "security", "permission", "permissions", "访问", "权限", "安全"]),
        Passage(id="P-04", source_id="policy-source", section="§5 · Changes and evidence",
                text="When a model, prompt or policy changes, follow only confirmed dependencies to identify what needs reassessment. For each affected control retain the dependency path, the reason and the evidence to refresh. Unconnected controls and evidence keep their prior status until another relevant change is identified.",
                node_ids=["model-runtime", "prompt-answer", "ctrl-citation", "ev-citation"], keywords=["change", "changes", "model", "prompt", "evidence", "dependency", "impact", "模型", "提示词", "变化", "影响", "证据"]),
        Passage(id="P-05", source_id="cssf-context", section="Official release · author-written summary",
                text="The CSSF and BCL report examines financial-sector AI adoption and governance. Its scope includes explainability and oversight. These themes motivate the example workflow; the release does not establish that the fictional copilot is high-risk or that its sample controls are legally sufficient.",
                node_ids=["cssf-context"], keywords=["CSSF", "BCL", "Luxembourg", "governance", "卢森堡", "监管"]),
    ]
    return nodes, edges, scenarios, sources, passages

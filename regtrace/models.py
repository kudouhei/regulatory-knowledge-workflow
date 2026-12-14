"""Small, explicit data contracts. Nothing in these models is a legal verdict."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Kind = Literal["source", "requirement", "control", "system", "evidence", "model", "prompt"]
Decision = Literal["APPROVED", "REJECTED"]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Node(Contract):
    id: str
    kind: Kind
    label: str
    description: str
    owner: str
    version: str
    source_url: str | None = None
    provenance: str = "Synthetic example, curated for this prototype."


class Edge(Contract):
    id: str
    source: str
    target: str
    relation: Literal["defines", "implemented_by", "protects", "evidenced_by", "affects", "context_for"]
    rationale: str
    verified: bool = True


class Scenario(Contract):
    id: str
    title: str
    description: str
    changed_node_ids: list[str]
    from_version: str
    to_version: str
    simulated: bool = True


class Source(Contract):
    id: str
    title: str
    kind: Literal["official_context", "synthetic_internal_policy", "uploaded_document"]
    url: str | None = None
    version: str
    description: str


class Passage(Contract):
    id: str
    source_id: str
    section: str
    text: str
    node_ids: list[str]
    keywords: list[str] = Field(default_factory=list)


class SearchRequest(Contract):
    question: str = Field(min_length=3, max_length=1000)


class AnalysisRequest(Contract):
    scenario_id: str = Field(min_length=1, max_length=100)


class ReviewRequest(Contract):
    decision: Decision
    reviewer: str = Field(min_length=2, max_length=100)
    rationale: str = Field(min_length=10, max_length=2000)
    graph_revision: str = Field(min_length=1, max_length=100)

    @field_validator("reviewer", "rationale")
    @classmethod
    def reject_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Please provide a name and a meaningful review rationale.")
        return value

from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


AIStatus = Literal[
    "pending",
    "acceptable",
    "needs_revision",
    "uncertain",
]


class Stage1ConceptAssessment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    concept_fit: Literal["مناسب", "نامناسب", "نامشخص"]
    evidence_fit: Literal["مناسب", "نامناسب", "ناکافی"]
    code_fit: Literal["مناسب", "نامناسب", "نامشخص"]
    issue_flags: list[str] = Field(default_factory=list)
    suggested_concept_text: str | None = None
    suggested_code_dimension: str | None = None
    evidence_passage_id: UUID | None = None
    evidence_quote: str | None = None
    evidence_reasoning: str
    code_reasoning: str
    reasoning: str
    confidence: float = Field(ge=0.0, le=1.0)

    @model_validator(mode="after")
    def validate_suggestion_and_quote(self):
        if self.suggested_concept_text is not None:
            if not self.suggested_concept_text.strip():
                raise ValueError("suggested_concept_text cannot be empty")
            if self.suggested_concept_text.strip() == "":
                raise ValueError("suggested_concept_text cannot be whitespace")

        if self.suggested_code_dimension is not None:
            if self.suggested_code_dimension.strip():
                raise ValueError(
                    "suggested_code_dimension must be null in Stage 1"
                )

        if self.evidence_quote is not None:
            if not self.evidence_quote.strip():
                raise ValueError("evidence_quote cannot be empty")
            if self.evidence_passage_id is None:
                raise ValueError(
                    "evidence_passage_id is required with evidence_quote"
                )

        if self.evidence_passage_id is not None and self.evidence_quote is None:
            raise ValueError(
                "evidence_quote is required with evidence_passage_id"
            )

        return self


class ConceptAssessment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    concept_id: UUID
    ai_assessment: "Stage1ConceptAssessment"
    ai_status: AIStatus


class Stage1BatchResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    assessments: list[ConceptAssessment] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_unique_concept_ids(self):
        ids = [item.concept_id for item in self.assessments]

        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate concept IDs in AI response")

        return self


def validate_stage1_batch(
    response: dict[str, Any],
    expected_concept_ids: list[UUID],
    evidence_by_concept_id: dict[UUID, list[str]] | None = None,
    passages_by_concept_id: dict[UUID, dict[UUID, str]] | None = None,
) -> Stage1BatchResult:
    result = Stage1BatchResult.model_validate(response)

    expected = set(expected_concept_ids)
    received = {item.concept_id for item in result.assessments}

    if len(expected) != len(expected_concept_ids):
        raise ValueError("Input batch contains duplicate concept IDs")

    missing = expected - received
    unexpected = received - expected

    if missing:
        raise ValueError(
            f"AI response is missing {len(missing)} concept IDs"
        )

    if unexpected:
        raise ValueError(
            f"AI response contains {len(unexpected)} unexpected concept IDs"
        )

    if evidence_by_concept_id is not None:
        for item in result.assessments:
            assessment = item.ai_assessment
            quote = assessment.evidence_quote
            passage_id = assessment.evidence_passage_id
            if quote is None:
                continue

            evidence_texts = evidence_by_concept_id.get(item.concept_id, [])
            if not evidence_texts:
                raise ValueError(
                    "AI evidence_quote has no source evidence relationship"
                )

            if passages_by_concept_id is not None:
                passages = passages_by_concept_id.get(item.concept_id, {})
                passage_text = passages.get(passage_id)
                if passage_text is None:
                    raise ValueError(
                        "AI evidence_passage_id is not linked to the concept"
                    )
                if quote not in passage_text:
                    raise ValueError(
                        "AI evidence_quote does not come from the supplied "
                        "source passage"
                    )
            elif not any(quote in evidence_text for evidence_text in evidence_texts):
                raise ValueError(
                    "AI evidence_quote does not come from the supplied "
                    "source evidence"
                )

    return result


class Stage2CategoryProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category_type: Literal[
        "causal_conditions",
        "context",
        "intervening_conditions",
        "action_interaction",
        "consequences",
    ]
    proposed_text: str = Field(min_length=1)
    source_concept_ids: list[UUID] = Field(min_length=1)
    evidence_links: list[dict[str, Any]] = Field(min_length=1)
    ai_status: Literal["acceptable", "needs_revision", "uncertain"]
    ai_assessment: dict[str, Any] = Field(default_factory=dict)


class Stage2AxialResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    central_phenomenon: str = Field(min_length=1)
    categories: list[Stage2CategoryProposal] = Field(min_length=5)

    @model_validator(mode="after")
    def validate_complete_categories(self):
        required = {
            "causal_conditions",
            "context",
            "intervening_conditions",
            "action_interaction",
            "consequences",
        }
        types = [item.category_type for item in self.categories]
        if len(types) != len(set(types)):
            raise ValueError("Duplicate Stage 2 category types")
        if set(types) != required:
            raise ValueError("Stage 2 requires all five axial coding categories")
        return self


def validate_stage2_batch(
    response: dict[str, Any],
    approved_concept_ids: list[UUID],
    evidence_by_concept_id: dict[UUID, list[dict[str, Any]]],
) -> Stage2AxialResult:
    result = Stage2AxialResult.model_validate(response)
    approved = set(approved_concept_ids)

    for category in result.categories:
        source_ids = set(category.source_concept_ids)
        if not source_ids or not source_ids.issubset(approved):
            raise ValueError(
                "Stage 2 category source_concept_ids must reference "
                "approved Stage 1 concepts"
            )

        for evidence in category.evidence_links:
            concept_id = UUID(str(evidence["concept_id"]))
            passage_id = UUID(str(evidence["passage_id"]))
            quote = evidence["evidence_quote"]
            if concept_id not in source_ids:
                raise ValueError(
                    "Stage 2 evidence concept_id is not in category source_concept_ids"
                )
            matching = evidence_by_concept_id.get(concept_id, [])
            if not any(
                UUID(str(item["passage_id"])) == passage_id
                and quote in item["passage_text"]
                for item in matching
            ):
                raise ValueError(
                    "Stage 2 evidence does not match the exact linked passage"
                )

    return result


class Phase4Item(BaseModel):
    model_config = ConfigDict(extra="forbid")
    item_type: Literal["category","subcategory","property","dimension","theme"]
    name: str = Field(min_length=1)
    description: str = Field(min_length=1)
    parent_name: str | None = None
    source_concept_ids: list[UUID] = Field(min_length=1)
    source_category_ids: list[UUID] = Field(default_factory=list)
    source_evidence: list[dict[str, Any]] = Field(min_length=1)
    abstraction_level: int = Field(default=0, ge=0)
    ai_status: Literal["acceptable","needs_revision","uncertain"]


class Phase4MergeProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_category_ids: list[UUID] = Field(min_length=2)
    rationale: str = Field(min_length=1)
    supporting_evidence: list[dict[str, Any]] = Field(min_length=1)
    expected_result: str = Field(min_length=1)

    @model_validator(mode="after")
    def validate_unique_source_categories(self):
        ids = [str(item) for item in self.source_category_ids]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate merge source category IDs")
        return self


class Phase4BatchResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[Phase4Item] = Field(min_length=1)
    merge_proposals: list[Phase4MergeProposal] = Field(default_factory=list)


def validate_phase4_batch(
    response: dict[str, Any],
    approved_repository_category_ids: list[UUID],
    approved_concept_ids: list[UUID],
    evidence_by_concept_id: dict[UUID, list[dict[str, Any]]],
) -> Phase4BatchResult:
    result = Phase4BatchResult.model_validate(response)
    repository_ids = set(approved_repository_category_ids)
    concept_ids = set(approved_concept_ids)
    if len({(i.item_type, i.name) for i in result.items}) != len(result.items):
        raise ValueError("Duplicate Phase 4 item names")
    names = {i.name for i in result.items}
    visiting = set()
    visited = set()

    def visit(name):
        if name in visiting:
            raise ValueError("Cyclic Phase 4 parent relationship")
        if name in visited:
            return
        visiting.add(name)
        item = next(i for i in result.items if i.name == name)
        if item.parent_name:
            if item.parent_name not in names:
                raise ValueError("Invalid or missing Phase 4 parent")
            visit(item.parent_name)
        visiting.remove(name)
        visited.add(name)

    for item in result.items:
        visit(item.name)
    for item in result.items:
        if item.item_type == "subcategory":
            if not item.parent_name:
                raise ValueError("A subcategory must reference a main category parent")
        elif item.parent_name:
            raise ValueError("Only subcategories may have a parent")
    for item in result.items:
        if not set(item.source_concept_ids).issubset(concept_ids):
            raise ValueError("Invalid or unapproved source concept reference")
        if item.source_category_ids and not set(item.source_category_ids).issubset(repository_ids):
            raise ValueError("Invalid Phase 3 repository category reference")
        for evidence in item.source_evidence:
            cid = UUID(str(evidence["concept_id"]))
            pid = UUID(str(evidence["passage_id"]))
            quote = evidence["evidence_quote"]
            if cid not in set(item.source_concept_ids):
                raise ValueError("Evidence concept_id is not in source_concept_ids")
            if not any(
                UUID(str(e["passage_id"])) == pid and quote in e["passage_text"]
                for e in evidence_by_concept_id.get(cid, [])
            ):
                raise ValueError("Evidence does not match the exact linked passage")
    for merge in result.merge_proposals:
        if not set(merge.source_category_ids).issubset(repository_ids):
            raise ValueError("Merge proposal has invalid source category references")
    return result


class Phase5EvidenceReference(BaseModel):
    model_config = ConfigDict(extra="forbid")
    concept_id: UUID
    passage_id: UUID
    evidence_quote: str = Field(min_length=1)
    interview_id: UUID | None = None


class Phase5RelationshipProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_category_id: UUID
    target_category_id: UUID
    relationship_type: str = Field(min_length=1)
    direction: str = Field(min_length=1)
    rationale: str = Field(min_length=1)
    supporting_evidence: list[Phase5EvidenceReference] = Field(min_length=1)
    contradicting_evidence: list[Phase5EvidenceReference] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)


class Phase5CoreCategoryProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category_id: UUID
    rationale: str = Field(min_length=1)
    supporting_evidence: list[Phase5EvidenceReference] = Field(min_length=1)
    contradicting_evidence: list[Phase5EvidenceReference] = Field(default_factory=list)
    related_category_ids: list[UUID] = Field(default_factory=list)


class Phase5CoherenceFinding(BaseModel):
    model_config = ConfigDict(extra="forbid")
    finding_type: str = Field(min_length=1)
    severity: Literal["info", "warning", "error"]
    title: str = Field(min_length=1)
    description: str = Field(min_length=1)
    evidence_references: list[Phase5EvidenceReference] = Field(default_factory=list)


class Phase5BatchResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    relationships: list[Phase5RelationshipProposal] = Field(default_factory=list)
    core_categories: list[Phase5CoreCategoryProposal] = Field(default_factory=list)
    coherence_findings: list[Phase5CoherenceFinding] = Field(default_factory=list)

    @model_validator(mode="after")
    def require_at_least_one_ai_proposal(self):
        if not self.relationships and not self.core_categories and not self.coherence_findings:
            raise ValueError("Phase 5 AI response contains no proposals")
        return self


def validate_phase5_batch(
    response: dict[str, Any],
    approved_category_ids: list[UUID],
    categories_by_id: dict[UUID, dict[str, Any]],
) -> Phase5BatchResult:
    result = Phase5BatchResult.model_validate(response)
    approved = set(approved_category_ids)

    for relationship in result.relationships:
        if relationship.source_category_id not in approved:
            raise ValueError("Relationship source category is not approved")
        if relationship.target_category_id not in approved:
            raise ValueError("Relationship target category is not approved")
        if relationship.source_category_id == relationship.target_category_id:
            raise ValueError("A relationship cannot connect a category to itself")
        endpoint_concept_ids = set()
        endpoint_evidence = []
        for category_id in (
            relationship.source_category_id,
            relationship.target_category_id,
        ):
            category = categories_by_id.get(category_id, {})
            endpoint_concept_ids.update(
                UUID(str(concept_id))
                for concept_id in category.get("source_concept_ids", [])
            )
            endpoint_evidence.extend(category.get("source_evidence", []))
        for evidence in relationship.supporting_evidence + relationship.contradicting_evidence:
            if evidence.concept_id not in endpoint_concept_ids:
                raise ValueError("Relationship evidence is outside endpoint categories")
            if not any(
                UUID(str(item.get("passage_id"))) == evidence.passage_id
                and evidence.evidence_quote in str(item.get("evidence_quote", ""))
                for item in endpoint_evidence
            ):
                raise ValueError("Relationship evidence is not traceable to approved category evidence")

    for core in result.core_categories:
        if core.category_id not in approved:
            raise ValueError("Core category is not an approved Phase 4 category")
        if not set(core.related_category_ids).issubset(approved):
            raise ValueError("Core category references an unapproved related category")
        core_category = categories_by_id.get(core.category_id, {})
        core_concept_ids = {
            UUID(str(concept_id))
            for concept_id in core_category.get("source_concept_ids", [])
        }
        core_evidence = core_category.get("source_evidence", [])
        for evidence in core.supporting_evidence + core.contradicting_evidence:
            if evidence.concept_id not in core_concept_ids:
                raise ValueError("Core evidence concept is not linked to the core category")
            if not any(
                UUID(str(item.get("passage_id"))) == evidence.passage_id
                and evidence.evidence_quote in str(item.get("evidence_quote", ""))
                for item in core_evidence
            ):
                raise ValueError("Core evidence is not traceable to approved category evidence")

    return result

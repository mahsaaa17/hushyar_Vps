from copy import deepcopy
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


AIStatus = Literal[
    "pending",
    "acceptable",
    "needs_revision",
    "uncertain",
]

ParadigmCategory = Literal[
    "causal_conditions",
    "context",
    "intervening_conditions",
    "action_interaction",
    "consequences",
]

PARADIGM_CATEGORY_ALIASES = {
    "causal_conditions": {
        "causal_conditions", "causal condition", "causal conditions",
        "شرایط علی", "شرایط علّی",
    },
    "context": {
        "context", "contextual condition", "contextual conditions",
        "شرایط زمینه‌ای", "شرایط زمینه اي",
    },
    "intervening_conditions": {
        "intervening condition", "intervening conditions",
        "شرایط مداخله‌گر", "شرایط مداخله گر",
    },
    "action_interaction": {
        "action_interaction", "action/interaction", "action/interaction strategies",
        "action interaction strategies", "راهبردهای کنش و تعامل",
        "راهبردهای کنش/تعامل",
    },
    "consequences": {
        "consequence", "consequences", "پیامد", "پیامدها",
    },
}


def canonical_paradigm_category(value: str | None) -> str | None:
    if not value:
        return None
    normalized = " ".join(value.strip().lower().split())
    for category, aliases in PARADIGM_CATEGORY_ALIASES.items():
        if normalized == category or normalized in aliases:
            return category
    return None


def original_paradigm_category(categories) -> str | None:
    if not isinstance(categories, list) or len(categories) != 1:
        return None
    category = categories[0]
    if not isinstance(category, dict):
        return None
    return canonical_paradigm_category(category.get("category"))


class Stage1FormulationAssessment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    outcome: Literal[
        "approved_unchanged",
        "needs_revision",
        "researcher_review_required",
    ]
    proposed_text: str | None = None
    reasoning: str

    @model_validator(mode="after")
    def validate_proposed_text(self):
        if not self.reasoning.strip():
            raise ValueError("Formulation reasoning cannot be empty")
        if self.outcome == "needs_revision":
            if not self.proposed_text or not self.proposed_text.strip():
                raise ValueError("A formulation revision requires proposed_text")
        elif self.proposed_text is not None:
            raise ValueError(
                "Only a formulation revision may include proposed_text"
            )
        return self


class Stage1ParadigmAssessment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    outcome: Literal[
        "approved_unchanged",
        "needs_revision",
        "researcher_review_required",
    ]
    proposed_category: ParadigmCategory | None = None
    reasoning: str

    @model_validator(mode="after")
    def validate_proposed_category(self):
        if not self.reasoning.strip():
            raise ValueError("Paradigm reasoning cannot be empty")
        if self.outcome == "needs_revision":
            if self.proposed_category is None:
                raise ValueError(
                    "A paradigm revision requires proposed_category"
                )
        elif self.proposed_category is not None:
            raise ValueError(
                "Only a paradigm revision may include proposed_category"
            )
        return self


class Stage1AuditAssessment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    formulation: Stage1FormulationAssessment
    paradigm: Stage1ParadigmAssessment
    evidence_passage_id: UUID | None = None
    evidence_quote: str | None = Field(default=None, max_length=240)
    evidence_assessment: Literal[
        "sufficient", "insufficient", "source_not_found"
    ]
    evidence_reasoning: str

    @model_validator(mode="after")
    def validate_evidence(self):
        if not self.evidence_reasoning.strip():
            raise ValueError("Evidence reasoning cannot be empty")
        if self.evidence_assessment == "sufficient":
            if self.evidence_passage_id is None or not self.evidence_quote:
                raise ValueError(
                    "Sufficient evidence requires a passage ID and quotation"
                )
        elif self.evidence_passage_id is not None or self.evidence_quote is not None:
            raise ValueError(
                "Insufficient evidence cannot include a supporting quotation"
            )
        if self.evidence_quote is not None and not self.evidence_quote.strip():
            raise ValueError("Evidence quotation cannot be empty")
        return self


class Stage1AuditItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    concept_id: UUID
    assessment: Stage1AuditAssessment


class Stage1AuditBatchResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    assessments: list[Stage1AuditItem] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_unique_concept_ids(self):
        ids = [item.concept_id for item in self.assessments]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate concept IDs in AI response")
        return self


def validate_stage1_audit_batch(
    response: dict[str, Any],
    expected_concept_ids: list[UUID],
    passages_by_concept_id: dict[UUID, dict[UUID, str]],
    original_concepts_by_id: dict[UUID, str] | None = None,
    original_categories_by_id: dict[UUID, list[dict[str, Any]]] | None = None,
) -> Stage1AuditBatchResult:
    normalized_response = deepcopy(response)
    if original_concepts_by_id is not None or original_categories_by_id is not None:
        for item in normalized_response.get("assessments", []):
            try:
                concept_id = UUID(str(item["concept_id"]))
                assessment = item["assessment"]
            except (KeyError, TypeError, ValueError):
                continue
            if not isinstance(assessment, dict):
                continue

            formulation = assessment.get("formulation", {})
            if isinstance(formulation, dict) and (
                formulation.get("outcome") == "approved_unchanged"
                and formulation.get("proposed_text") is not None
            ):
                original_text = (original_concepts_by_id or {}).get(concept_id)
                proposed_text = formulation["proposed_text"]
                if (
                    original_text is None
                    or not isinstance(proposed_text, str)
                    or proposed_text.strip() != original_text.strip()
                ):
                    raise ValueError(
                        "Unchanged formulation cannot include a different proposal"
                    )
                formulation["proposed_text"] = None

            paradigm = assessment.get("paradigm", {})
            if isinstance(paradigm, dict) and (
                paradigm.get("outcome") == "approved_unchanged"
                and paradigm.get("proposed_category") is not None
            ):
                original_category = original_paradigm_category(
                    (original_categories_by_id or {}).get(concept_id)
                )
                proposed_category = canonical_paradigm_category(
                    paradigm["proposed_category"]
                )
                if original_category is None or proposed_category != original_category:
                    raise ValueError(
                        "Unchanged paradigm assessment cannot include a different proposal"
                    )
                paradigm["proposed_category"] = None

    result = Stage1AuditBatchResult.model_validate(normalized_response)
    expected = set(expected_concept_ids)
    received = {item.concept_id for item in result.assessments}

    if len(expected) != len(expected_concept_ids):
        raise ValueError("Input batch contains duplicate concept IDs")
    if expected - received:
        raise ValueError(
            f"AI response is missing {len(expected - received)} concept IDs"
        )
    if received - expected:
        raise ValueError(
            f"AI response contains {len(received - expected)} unexpected concept IDs"
        )

    for item in result.assessments:
        assessment = item.assessment
        if assessment.evidence_assessment != "sufficient":
            if (
                assessment.formulation.outcome != "researcher_review_required"
                or assessment.paradigm.outcome != "researcher_review_required"
            ):
                raise ValueError(
                    "Insufficient evidence requires researcher review for both "
                    "assessment dimensions"
                )
            continue
        passage_text = passages_by_concept_id.get(item.concept_id, {}).get(
            assessment.evidence_passage_id
        )
        if passage_text is None:
            raise ValueError(
                "AI evidence_passage_id is not linked to the concept"
            )
        if assessment.evidence_quote not in passage_text:
            raise ValueError(
                "AI evidence_quote does not come from the supplied source passage"
            )
    return result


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


class Stage2EvidenceLink(BaseModel):
    model_config = ConfigDict(extra="forbid")

    concept_id: UUID
    passage_id: UUID
    evidence_quote: str = Field(min_length=1, max_length=600)
    code_id: UUID | None = None

    @model_validator(mode="after")
    def validate_quote(self):
        if not self.evidence_quote.strip():
            raise ValueError("Evidence quotation cannot be empty")
        return self


class Stage2CodeLink(BaseModel):
    model_config = ConfigDict(extra="forbid")

    concept_id: UUID
    code_id: UUID


class Stage2ItemProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_key: str = Field(min_length=1, max_length=80)
    parent_key: str | None = Field(default=None, max_length=80)
    item_type: Literal["category", "subcategory", "property", "dimension"]
    name: str = Field(min_length=1)
    description: str | None = None
    abstraction_level: int = Field(default=0, ge=0)
    category_type: ParadigmCategory | None = None
    paradigm_ai_status: Literal["acceptable", "needs_revision", "uncertain"] | None = None
    paradigm_ai_assessment: dict[str, Any] = Field(default_factory=dict)
    source_concept_ids: list[UUID] = Field(min_length=1)
    source_code_ids: list[UUID] = Field(default_factory=list)
    source_code_links: list[Stage2CodeLink] = Field(default_factory=list)
    evidence_links: list[Stage2EvidenceLink] = Field(min_length=1)
    ai_status: Literal["acceptable", "needs_revision", "uncertain"]
    ai_assessment: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_item_classification(self):
        if self.item_type == "category":
            if self.paradigm_ai_status is None:
                raise ValueError("Categories require an AI paradigm assessment")
            if (
                self.paradigm_ai_status == "acceptable"
                and self.category_type is None
            ):
                raise ValueError(
                    "An acceptable paradigm assessment requires a category type"
                )
            if self.parent_key is not None:
                raise ValueError("A category cannot have a parent item")
        elif self.category_type is not None or self.paradigm_ai_status is not None:
            raise ValueError(
                "Only category items may have a paradigm classification"
            )
        elif self.paradigm_ai_assessment:
            raise ValueError(
                "Only category items may have a paradigm AI assessment"
            )
        return self


class Stage2UnassignedInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    concept_id: UUID
    source_code_ids: list[UUID] = Field(default_factory=list)
    reason: str = Field(min_length=1)
    evidence_links: list[Stage2EvidenceLink] = Field(min_length=1)
    ai_status: Literal["acceptable", "needs_revision", "uncertain"]

    @model_validator(mode="after")
    def validate_reason(self):
        if not self.reason.strip():
            raise ValueError("Unassigned input reason cannot be empty")
        return self


class Stage2AxialResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    central_phenomenon: str = Field(min_length=1)
    central_phenomenon_source_concept_ids: list[UUID] = Field(min_length=1)
    central_phenomenon_source_code_ids: list[UUID] = Field(default_factory=list)
    central_phenomenon_source_code_links: list[Stage2CodeLink] = Field(
        default_factory=list
    )
    central_phenomenon_evidence_links: list[Stage2EvidenceLink] = Field(min_length=1)
    ai_status: Literal["acceptable", "needs_revision", "uncertain"]
    ai_assessment: dict[str, Any] = Field(default_factory=dict)
    items: list[Stage2ItemProposal] = Field(default_factory=list)
    unassigned_inputs: list[Stage2UnassignedInput] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_item_tree(self):
        items_by_key = {item.item_key: item for item in self.items}
        keys = [item.item_key for item in self.items]
        if len(keys) != len(set(keys)):
            raise ValueError("Duplicate Stage 2 item keys")

        allowed_parents = {
            "category": set(),
            "subcategory": {"category"},
            "property": {"category", "subcategory"},
            "dimension": {"category", "subcategory", "property"},
        }
        for item in self.items:
            if item.parent_key is None:
                if item.item_type != "category":
                    raise ValueError(
                        f"{item.item_type} items require a parent category"
                    )
                continue
            parent = items_by_key.get(item.parent_key)
            if parent is None:
                raise ValueError("Stage 2 item parent_key does not exist")
            if parent.item_type not in allowed_parents[item.item_type]:
                raise ValueError("Invalid Stage 2 item hierarchy")

        if len({item.concept_id for item in self.unassigned_inputs}) != len(
            self.unassigned_inputs
        ):
            raise ValueError("Duplicate unassigned concept IDs")
        return self


def validate_stage2_batch(
    response: dict[str, Any],
    approved_concept_ids: list[UUID],
    approved_code_ids: list[UUID],
    code_concept_ids: dict[UUID, set[UUID]],
    evidence_by_concept_id: dict[UUID, list[dict[str, Any]]],
) -> Stage2AxialResult:
    result = Stage2AxialResult.model_validate(response)
    approved_concepts = set(approved_concept_ids)
    approved_codes = set(approved_code_ids)

    if len(approved_concepts) != len(approved_concept_ids):
        raise ValueError("Stage 2 input contains duplicate concept IDs")
    if len(approved_codes) != len(approved_code_ids):
        raise ValueError("Stage 2 input contains duplicate code IDs")

    def validate_sources(concept_ids, code_ids, code_links, evidence_links):
        concepts = set(concept_ids)
        codes = set(code_ids)
        if not concepts or not concepts.issubset(approved_concepts):
            raise ValueError(
                "Stage 2 source_concept_ids must reference approved Stage 1 concepts"
            )
        if not codes.issubset(approved_codes):
            raise ValueError(
                "Stage 2 source_code_ids must reference researcher-confirmed codes"
            )
        linked_codes = set()
        for link in code_links:
            if link.concept_id not in concepts or link.code_id not in codes:
                raise ValueError(
                    "Stage 2 source code link is outside the item's source IDs"
                )
            if link.concept_id not in code_concept_ids.get(link.code_id, set()):
                raise ValueError(
                    "Stage 2 source code link does not match the original association"
                )
            linked_codes.add(link.code_id)
        if linked_codes != codes:
            raise ValueError(
                "Every source code must retain its original concept association"
            )
        for evidence in evidence_links:
            concept_id = evidence.concept_id
            if concept_id not in concepts:
                raise ValueError(
                    "Stage 2 evidence concept_id is not in source_concept_ids"
                )
            if evidence.code_id is not None:
                if evidence.code_id not in codes:
                    raise ValueError(
                        "Stage 2 evidence code_id is not in source_code_ids"
                    )
                if concept_id not in code_concept_ids.get(evidence.code_id, set()):
                    raise ValueError(
                        "Stage 2 evidence code is not linked to its source concept"
                    )
            matching = evidence_by_concept_id.get(concept_id, [])
            if not any(
                UUID(str(item["passage_id"])) == evidence.passage_id
                and evidence.evidence_quote in item["passage_text"]
                for item in matching
            ):
                raise ValueError(
                    "Stage 2 evidence does not match the exact linked passage"
                )

    validate_sources(
        result.central_phenomenon_source_concept_ids,
        result.central_phenomenon_source_code_ids,
        result.central_phenomenon_source_code_links,
        result.central_phenomenon_evidence_links,
    )

    assigned_concepts = set()
    assigned_codes = set()
    for item in result.items:
        validate_sources(
            item.source_concept_ids,
            item.source_code_ids,
            item.source_code_links,
            item.evidence_links,
        )
        assigned_concepts.update(item.source_concept_ids)
        assigned_codes.update(item.source_code_ids)

    unassigned_concepts = set()
    unassigned_codes = set()
    for unassigned in result.unassigned_inputs:
        concept_ids = [unassigned.concept_id]
        validate_sources(
            concept_ids,
            unassigned.source_code_ids,
            [
                Stage2CodeLink(
                    concept_id=unassigned.concept_id,
                    code_id=code_id,
                )
                for code_id in unassigned.source_code_ids
            ],
            unassigned.evidence_links,
        )
        for code_id in unassigned.source_code_ids:
            if unassigned.concept_id not in code_concept_ids.get(code_id, set()):
                raise ValueError(
                    "Unassigned code is not linked to its source concept"
                )
        unassigned_concepts.add(unassigned.concept_id)
        unassigned_codes.update(unassigned.source_code_ids)

    if assigned_concepts | unassigned_concepts != approved_concepts:
        raise ValueError(
            "Every approved concept must be assigned or have an unassigned reason"
        )
    if assigned_codes | unassigned_codes != approved_codes:
        raise ValueError(
            "Every researcher-confirmed code must be assigned or have an unassigned reason"
        )
    if assigned_codes.intersection(unassigned_codes):
        raise ValueError("A source code cannot be both assigned and unassigned")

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

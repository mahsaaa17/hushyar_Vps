from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


AIStatus = Literal[
    "pending",
    "acceptable",
    "needs_revision",
    "uncertain",
]


class ConceptAssessment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    concept_id: UUID
    ai_assessment: dict[str, Any]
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

    return result

"""Strict internal proposal contract, shared by generation and workflow validation."""

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.extraction import ExtractionItem


class GroundedExtractionItem(ExtractionItem):
    evidence_quote: str = Field(min_length=1, max_length=4000)


class GroundedExtractionResult(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    items: list[GroundedExtractionItem] = Field(max_length=50)

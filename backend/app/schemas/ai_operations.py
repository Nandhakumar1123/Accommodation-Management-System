from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class AiOperationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=3, max_length=500)
    confirmed: bool = False
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)

    @field_validator("query")
    @classmethod
    def trim_query(cls, value: str) -> str:
        value = " ".join(value.split())
        if len(value) < 3:
            raise ValueError("query must contain at least 3 non-whitespace characters")
        return value


class AiOperationResponse(BaseModel):
    status: Literal["completed", "confirmation_required", "unsupported"]
    intent: str
    summary: str
    parameters: dict = Field(default_factory=dict)
    message: str
    results: list[dict] = Field(default_factory=list)
    result_count: int = 0
    requires_confirmation: bool = False
    original_query: str

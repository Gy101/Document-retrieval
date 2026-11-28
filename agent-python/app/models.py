from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class RunStatus(str, Enum):
    RUNNING = "RUNNING"
    WAITING_APPROVAL = "WAITING_APPROVAL"
    COMPLETED = "COMPLETED"
    REJECTED = "REJECTED"
    FAILED = "FAILED"


class StepStatus(str, Enum):
    OK = "OK"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"


class AgentStep(BaseModel):
    seq: int
    tool: str
    title: str
    status: StepStatus = StepStatus.OK
    input_summary: str = ""
    observation: str = ""
    diff_count: int = 0
    duration_ms: int = 0
    estimated_tokens: int = 0


class RunRecord(BaseModel):
    run_id: str
    template_id: int
    file_name: str
    source_path: str = ""
    custom_rules: str = ""
    status: RunStatus = RunStatus.RUNNING
    plan: dict[str, Any] = Field(default_factory=dict)
    decisions: list[dict[str, Any]] = Field(default_factory=list)
    steps: list[AgentStep] = Field(default_factory=list)
    observations: list[str] = Field(default_factory=list)
    diffs: list[dict[str, Any]] = Field(default_factory=list)
    summary: str | None = None
    high_count: int = 0
    middle_count: int = 0
    low_count: int = 0
    token_used: int = 0
    llm_tokens: int = 0
    token_budget: int = 0
    approval_required: bool = False
    approval_reason: str = ""
    approval_status: str = "NONE"
    approval_comment: str = ""
    error: str | None = None
    state: dict[str, Any] = Field(default_factory=dict)
    created_at: str = Field(default_factory=utc_now)
    updated_at: str = Field(default_factory=utc_now)


class CreateRunResponse(BaseModel):
    run_id: str
    status: RunStatus


class ApproveRequest(BaseModel):
    approved: bool
    comment: str = ""


class RunView(BaseModel):
    run: RunRecord

"""Result shapes shared by the node (which produces them) and the coordinator."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

MAX_LOG_BYTES = 256 * 1024


class JobStatus(StrEnum):
    QUEUED = "queued"
    LEASED = "leased"
    PASSED = "passed"
    FAILED = "failed"
    """The firmware ran and a step did not succeed: the project's bug."""
    ERROR = "error"
    """The node or board could not run the job: infrastructure, not the project."""
    CANCELLED = "cancelled"

    @property
    def finished(self) -> bool:
        return self in {JobStatus.PASSED, JobStatus.FAILED, JobStatus.ERROR, JobStatus.CANCELLED}


class StepStatus(StrEnum):
    PASSED = "passed"
    FAILED = "failed"
    SKIPPED = "skipped"


class StepResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    index: int
    description: str
    status: StepStatus
    elapsed_s: float = 0.0
    detail: str | None = None


class JobResult(BaseModel):
    """What a node reports back when a job ends."""

    model_config = ConfigDict(extra="forbid")

    status: JobStatus
    steps: list[StepResult] = Field(default_factory=list)
    summary: str = Field(default="", max_length=2000)
    log: str = Field(default="", description="Serial transcript, truncated to the last 256 KiB.")
    duration_s: float = 0.0


def truncate_log(text: str, limit: int = MAX_LOG_BYTES) -> str:
    """Keep the tail of a log, which is where failures usually are."""
    data = text.encode("utf-8", errors="replace")
    if len(data) <= limit:
        return text
    tail = data[-limit:].decode("utf-8", errors="ignore")
    return f"[... {len(data) - limit} earlier bytes dropped ...]\n{tail}"

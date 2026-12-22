"""Request and response bodies of the coordinator's HTTP API (v1)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from firmgrid.results import JobResult, JobStatus


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BoardInfo(_Body):
    id: str
    family: str


class HeartbeatRequest(_Body):
    agent_version: str = Field(max_length=40)
    boards: list[BoardInfo] = Field(max_length=32)
    accept_projects: list[str] = Field(default_factory=lambda: ["*"], max_length=200)


class LeaseRequest(_Body):
    idle_board_ids: list[str] = Field(min_length=1, max_length=32)


class LeasedArtifact(_Body):
    name: str
    id: str
    sha256: str
    size: int


class LeaseResponse(_Body):
    job_id: str
    board_id: str
    project: str
    spec: dict[str, Any]
    artifacts: list[LeasedArtifact]
    lease_expires_at: float


class ArtifactView(_Body):
    id: str
    sha256: str
    size: int


class SubmitJobRequest(_Body):
    spec: dict[str, Any]
    artifacts: dict[str, str] = Field(description="Artifact name in the spec -> uploaded id.")
    repo: str | None = Field(default=None, max_length=200)
    ref: str | None = Field(default=None, max_length=255)
    sha: str | None = Field(default=None, max_length=64)
    run_url: str | None = Field(default=None, max_length=500)


class JobView(_Body):
    id: str
    project: str
    board: str
    status: JobStatus
    attempts: int
    node: str | None = None
    board_id: str | None = None
    repo: str | None = None
    ref: str | None = None
    sha: str | None = None
    run_url: str | None = None
    created_at: float
    started_at: float | None = None
    finished_at: float | None = None
    result: JobResult | None = None

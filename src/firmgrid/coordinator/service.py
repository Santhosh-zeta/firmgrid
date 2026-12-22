"""Coordinator logic: artifacts, jobs, leases and results.

Kept apart from the HTTP layer so it can be tested directly and so the
scheduling rules are in one readable place.
"""

from __future__ import annotations

import hashlib
import os
import tempfile
import time
from pathlib import Path
from typing import BinaryIO

from pydantic import ValidationError

from firmgrid.coordinator.db import Database, Principal, new_id
from firmgrid.protocol import (
    ArtifactView,
    BoardInfo,
    HeartbeatRequest,
    JobView,
    LeasedArtifact,
    LeaseResponse,
    SubmitJobRequest,
)
from firmgrid.results import JobResult, JobStatus, truncate_log
from firmgrid.spec import JobSpec

MAX_ARTIFACT_BYTES = 16 * 1024 * 1024
LEASE_GRACE_S = 120
"""Extra time on top of a job's own timeout for downloading and flashing."""
MAX_ATTEMPTS = 2
"""A job whose lease expires is retried once on another board, then marked error."""
NODE_STALE_S = 120
DEFAULT_MAX_ACTIVE_JOBS = 20
"""How many queued or running jobs one project may have at once."""


class ServiceError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


class Coordinator:
    def __init__(
        self,
        db: Database,
        artifact_dir: str | Path,
        *,
        max_active_jobs: int = DEFAULT_MAX_ACTIVE_JOBS,
    ) -> None:
        if max_active_jobs < 1:
            raise ValueError("max_active_jobs must be at least 1")
        self.max_active_jobs = max_active_jobs
        self.db = db
        self.artifact_dir = Path(artifact_dir)
        self.artifact_dir.mkdir(parents=True, exist_ok=True)

    # -- artifacts --------------------------------------------------------------

    def store_artifact(self, project: Principal, stream: BinaryIO) -> ArtifactView:
        digest = hashlib.sha256()
        size = 0
        fd, tmp_name = tempfile.mkstemp(dir=self.artifact_dir, prefix=".upload-")
        try:
            with os.fdopen(fd, "wb") as out:
                while chunk := stream.read(1024 * 1024):
                    size += len(chunk)
                    if size > MAX_ARTIFACT_BYTES:
                        limit = MAX_ARTIFACT_BYTES
                        raise ServiceError(413, f"artifacts are limited to {limit} bytes")
                    digest.update(chunk)
                    out.write(chunk)
            if size == 0:
                raise ServiceError(400, "the artifact is empty")
            artifact_id = new_id("art")
            final = self.artifact_dir / artifact_id
            os.replace(tmp_name, final)
        except BaseException:
            Path(tmp_name).unlink(missing_ok=True)
            raise
        sha = digest.hexdigest()
        with self.db.tx() as c:
            c.execute(
                "INSERT INTO artifacts (id, project_id, sha256, size, path, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (artifact_id, project.id, sha, size, str(final), time.time()),
            )
        return ArtifactView(id=artifact_id, sha256=sha, size=size)

    def artifact_path_for_node(self, node: Principal, artifact_id: str) -> Path:
        """A node may download an artifact only while it holds a lease on a job using it."""
        rows = self.db.all(
            "SELECT artifacts_json FROM jobs WHERE node_id = ? AND status = ?",
            node.id,
            JobStatus.LEASED.value,
        )
        allowed = any(artifact_id in self.db.loads(r["artifacts_json"]).values() for r in rows)
        if not allowed:
            raise ServiceError(404, "no such artifact for this node")
        row = self.db.one("SELECT path FROM artifacts WHERE id = ?", artifact_id)
        if row is None:
            raise ServiceError(404, "no such artifact")
        return Path(row["path"])

    # -- jobs -------------------------------------------------------------------

    def submit(self, project: Principal, body: SubmitJobRequest) -> JobView:
        try:
            spec = JobSpec.model_validate(body.spec)
        except ValidationError as exc:
            raise ServiceError(422, f"invalid job spec: {exc}") from exc
        missing = set(spec.artifact_names) - set(body.artifacts)
        extra = set(body.artifacts) - set(spec.artifact_names)
        if missing or extra:
            parts = []
            if missing:
                parts.append(f"missing artifacts: {', '.join(sorted(missing))}")
            if extra:
                parts.append(f"artifacts not used by the spec: {', '.join(sorted(extra))}")
            raise ServiceError(422, "; ".join(parts))
        for artifact_id in body.artifacts.values():
            row = self.db.one(
                "SELECT 1 FROM artifacts WHERE id = ? AND project_id = ?", artifact_id, project.id
            )
            if row is None:
                raise ServiceError(422, f"artifact {artifact_id} was not uploaded by this project")

        job_id = new_id("job")
        now = time.time()
        with self.db.tx() as c:
            active = c.execute(
                "SELECT COUNT(*) FROM jobs WHERE project_id = ? AND status IN (?, ?)",
                (project.id, JobStatus.QUEUED.value, JobStatus.LEASED.value),
            ).fetchone()[0]
            if active >= self.max_active_jobs:
                raise ServiceError(
                    429,
                    f"this project already has {active} queued or running jobs, the limit is "
                    f"{self.max_active_jobs}; wait for some to finish or cancel them",
                )
            c.execute(
                "INSERT INTO jobs (id, project_id, board, spec_json, artifacts_json, status,"
                " repo, ref, sha, run_url, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (
                    job_id,
                    project.id,
                    spec.board,
                    self.db.dumps(spec.model_dump(mode="json")),
                    self.db.dumps(body.artifacts),
                    JobStatus.QUEUED.value,
                    body.repo,
                    body.ref,
                    body.sha,
                    body.run_url,
                    now,
                ),
            )
        return self.get_job(project, job_id)

    def get_job(self, project: Principal, job_id: str) -> JobView:
        self._expire_leases()
        row = self.db.one(
            "SELECT j.*, p.name AS project_name, n.name AS node_name FROM jobs j"
            " JOIN projects p ON p.id = j.project_id LEFT JOIN nodes n ON n.id = j.node_id"
            " WHERE j.id = ? AND j.project_id = ?",
            job_id,
            project.id,
        )
        if row is None:
            raise ServiceError(404, "no such job")
        result = self.db.loads(row["result_json"])
        return JobView(
            id=row["id"],
            project=row["project_name"],
            board=row["board"],
            status=JobStatus(row["status"]),
            attempts=row["attempts"],
            node=row["node_name"],
            board_id=row["board_id"],
            repo=row["repo"],
            ref=row["ref"],
            sha=row["sha"],
            run_url=row["run_url"],
            created_at=row["created_at"],
            started_at=row["started_at"],
            finished_at=row["finished_at"],
            result=JobResult.model_validate(result) if result else None,
        )

    def cancel(self, project: Principal, job_id: str) -> JobView:
        with self.db.tx() as c:
            cur = c.execute(
                "UPDATE jobs SET status = ?, finished_at = ? WHERE id = ? AND project_id = ?"
                " AND status IN (?, ?)",
                (
                    JobStatus.CANCELLED.value,
                    time.time(),
                    job_id,
                    project.id,
                    JobStatus.QUEUED.value,
                    JobStatus.LEASED.value,
                ),
            )
        if cur.rowcount == 0:
            self.get_job(project, job_id)  # 404 if it isn't theirs
            raise ServiceError(409, "only queued or running jobs can be cancelled")
        return self.get_job(project, job_id)

    # -- nodes ------------------------------------------------------------------

    def heartbeat(self, node: Principal, body: HeartbeatRequest) -> None:
        with self.db.tx() as c:
            c.execute(
                "UPDATE nodes SET agent_version = ?, boards_json = ?, accept_json = ?,"
                " last_seen = ? WHERE id = ?",
                (
                    body.agent_version,
                    self.db.dumps([b.model_dump() for b in body.boards]),
                    self.db.dumps(body.accept_projects),
                    time.time(),
                    node.id,
                ),
            )

    def lease(self, node: Principal, idle_board_ids: list[str]) -> LeaseResponse | None:
        """Give the node the oldest queued job that one of its idle boards can run."""
        self._expire_leases()
        row = self.db.one("SELECT boards_json, accept_json FROM nodes WHERE id = ?", node.id)
        if row is None:
            raise ServiceError(404, "unknown node")
        boards = [BoardInfo.model_validate(b) for b in self.db.loads(row["boards_json"])]
        accept = set(self.db.loads(row["accept_json"]))
        busy = {
            r["board_id"]
            for r in self.db.all(
                "SELECT board_id FROM jobs WHERE node_id = ? AND status = ?",
                node.id,
                JobStatus.LEASED.value,
            )
        }
        idle = [b for b in boards if b.id in set(idle_board_ids) and b.id not in busy]
        if not idle:
            return None
        families = sorted({b.family for b in idle})

        with self.db.tx() as c:
            # Only "?" placeholders are joined into the SQL; the values are bound.
            marks = ",".join("?" * len(families))
            sql = (
                "SELECT j.id, j.board, j.spec_json, j.artifacts_json, p.name AS project_name"  # noqa: S608
                " FROM jobs j JOIN projects p ON p.id = j.project_id"
                " WHERE j.status = ? AND p.approved = 1 AND j.board IN (" + marks + ")"
                " ORDER BY j.created_at LIMIT 50"
            )
            candidates = c.execute(sql, (JobStatus.QUEUED.value, *families)).fetchall()
            for job in candidates:
                if "*" not in accept and job["project_name"] not in accept:
                    continue
                board = next(b for b in idle if b.family == job["board"])
                spec = self.db.loads(job["spec_json"])
                expires = time.time() + float(spec["timeout_s"]) + LEASE_GRACE_S
                c.execute(
                    "UPDATE jobs SET status = ?, node_id = ?, board_id = ?, lease_expires_at = ?,"
                    " attempts = attempts + 1, started_at = ? WHERE id = ?",
                    (JobStatus.LEASED.value, node.id, board.id, expires, time.time(), job["id"]),
                )
                names = self.db.loads(job["artifacts_json"])
                artifacts = []
                for name, artifact_id in names.items():
                    art = c.execute(
                        "SELECT sha256, size FROM artifacts WHERE id = ?", (artifact_id,)
                    ).fetchone()
                    artifacts.append(
                        LeasedArtifact(
                            name=name, id=artifact_id, sha256=art["sha256"], size=art["size"]
                        )
                    )
                return LeaseResponse(
                    job_id=job["id"],
                    board_id=board.id,
                    project=job["project_name"],
                    spec=spec,
                    artifacts=artifacts,
                    lease_expires_at=expires,
                )
        return None

    def report(self, node: Principal, job_id: str, result: JobResult) -> None:
        if not result.status.finished or result.status is JobStatus.CANCELLED:
            raise ServiceError(422, "a node reports passed, failed or error")
        result = result.model_copy(update={"log": truncate_log(result.log)})
        with self.db.tx() as c:
            cur = c.execute(
                "UPDATE jobs SET status = ?, result_json = ?, finished_at = ?, lease_expires_at"
                " = NULL WHERE id = ? AND node_id = ? AND status = ?",
                (
                    result.status.value,
                    self.db.dumps(result.model_dump(mode="json")),
                    time.time(),
                    job_id,
                    node.id,
                    JobStatus.LEASED.value,
                ),
            )
        if cur.rowcount == 0:
            raise ServiceError(409, "this node does not hold a lease on that job")

    def network_status(self) -> dict[str, object]:
        """Public, anonymous summary: which board families are online right now."""
        cutoff = time.time() - NODE_STALE_S
        families: dict[str, int] = {}
        online = 0
        for row in self.db.all("SELECT boards_json FROM nodes WHERE last_seen >= ?", cutoff):
            online += 1
            for board in self.db.loads(row["boards_json"]):
                families[board["family"]] = families.get(board["family"], 0) + 1
        queued = self.db.one(
            "SELECT COUNT(*) AS n FROM jobs WHERE status = ?", JobStatus.QUEUED.value
        )
        return {"nodes_online": online, "boards": families, "jobs_queued": queued["n"]}

    def recent_jobs(self, limit: int = 20) -> list[dict[str, object]]:
        """Recently finished jobs for the public dashboard. No logs, tokens or artifacts."""
        rows = self.db.all(
            "SELECT j.board, j.status, j.started_at, j.finished_at, p.name AS project"
            " FROM jobs j JOIN projects p ON p.id = j.project_id"
            " WHERE j.finished_at IS NOT NULL ORDER BY j.finished_at DESC LIMIT ?",
            limit,
        )
        return [
            {
                "project": r["project"],
                "board": r["board"],
                "status": r["status"],
                "finished_at": r["finished_at"],
                "duration_s": (
                    None
                    if r["started_at"] is None
                    else max(0.0, r["finished_at"] - r["started_at"])
                ),
            }
            for r in rows
        ]

    def stats_24h(self) -> dict[str, int]:
        since = time.time() - 86400
        rows = self.db.all(
            "SELECT status, COUNT(*) AS n FROM jobs WHERE finished_at >= ? GROUP BY status", since
        )
        return {r["status"]: r["n"] for r in rows}

    # -- housekeeping -------------------------------------------------------------

    def _expire_leases(self) -> None:
        now = time.time()
        with self.db.tx() as c:
            c.execute(
                "UPDATE jobs SET status = ?, node_id = NULL, board_id = NULL,"
                " lease_expires_at = NULL WHERE status = ? AND lease_expires_at < ?"
                " AND attempts < ?",
                (JobStatus.QUEUED.value, JobStatus.LEASED.value, now, MAX_ATTEMPTS),
            )
            failed = JobResult(
                status=JobStatus.ERROR,
                summary=f"no node finished this job in {MAX_ATTEMPTS} attempts",
            )
            c.execute(
                "UPDATE jobs SET status = ?, result_json = ?, finished_at = ?,"
                " lease_expires_at = NULL WHERE status = ? AND lease_expires_at < ?",
                (
                    JobStatus.ERROR.value,
                    self.db.dumps(failed.model_dump(mode="json")),
                    now,
                    JobStatus.LEASED.value,
                    now,
                ),
            )

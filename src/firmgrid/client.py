"""HTTP clients for the coordinator API: one for projects, one for nodes."""

from __future__ import annotations

import hashlib
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

from firmgrid import __version__
from firmgrid.protocol import (
    ArtifactView,
    HeartbeatRequest,
    JobView,
    LeaseRequest,
    LeaseResponse,
    SubmitJobRequest,
)
from firmgrid.results import JobResult


class ApiError(RuntimeError):
    def __init__(self, status: int, detail: str) -> None:
        super().__init__(f"coordinator returned {status}: {detail}")
        self.status = status
        self.detail = detail


def _check(response: httpx.Response) -> httpx.Response:
    if response.is_success:
        return response
    try:
        detail = response.json().get("detail", response.text)
    except ValueError:
        detail = response.text
    raise ApiError(response.status_code, str(detail))


class _Base:
    def __init__(
        self, base_url: str, token: str, *, http: httpx.Client | None = None, timeout: float = 30
    ) -> None:
        headers = {
            "Authorization": f"Bearer {token}",
            "User-Agent": f"firmgrid/{__version__}",
        }
        if http is None:
            http = httpx.Client(base_url=base_url.rstrip("/"), timeout=timeout)
        http.headers.update(headers)
        self.http = http

    def close(self) -> None:
        self.http.close()


class ProjectClient(_Base):
    def upload(self, path: Path) -> ArtifactView:
        with path.open("rb") as fh:
            response = self.http.post(
                "/v1/artifacts", files={"file": (path.name, fh, "application/octet-stream")}
            )
        return ArtifactView.model_validate(_check(response).json())

    def submit(self, body: SubmitJobRequest) -> JobView:
        response = self.http.post("/v1/jobs", json=body.model_dump(mode="json"))
        return JobView.model_validate(_check(response).json())

    def get(self, job_id: str) -> JobView:
        return JobView.model_validate(_check(self.http.get(f"/v1/jobs/{job_id}")).json())

    def cancel(self, job_id: str) -> JobView:
        response = self.http.post(f"/v1/jobs/{job_id}/cancel")
        return JobView.model_validate(_check(response).json())

    def wait(
        self,
        job_id: str,
        *,
        timeout_s: float,
        poll_s: float = 5,
        on_change: Callable[[JobView], None] | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> JobView:
        """Poll until the job finishes or ``timeout_s`` passes."""
        end = clock() + timeout_s
        last_status = None
        while True:
            job = self.get(job_id)
            if job.status != last_status and on_change:
                on_change(job)
            last_status = job.status
            if job.status.finished:
                return job
            if clock() >= end:
                return job
            sleep(poll_s)


class NodeClient(_Base):
    def heartbeat(self, body: HeartbeatRequest) -> None:
        _check(self.http.post("/v1/node/heartbeat", json=body.model_dump(mode="json")))

    def lease(self, idle_board_ids: list[str]) -> LeaseResponse | None:
        body = LeaseRequest(idle_board_ids=idle_board_ids)
        response = _check(self.http.post("/v1/node/lease", json=body.model_dump()))
        if response.status_code == 204 or not response.content:
            return None
        return LeaseResponse.model_validate(response.json())

    def download(self, artifact_id: str, dest: Path, *, sha256: str, size: int) -> Path:
        """Download an artifact and verify its size and checksum before keeping it."""
        digest = hashlib.sha256()
        received = 0
        partial = dest.with_suffix(dest.suffix + ".part")
        with self.http.stream("GET", f"/v1/node/artifacts/{artifact_id}") as response:
            _check_stream(response)
            with partial.open("wb") as out:
                for chunk in response.iter_bytes():
                    received += len(chunk)
                    if received > size:
                        break
                    digest.update(chunk)
                    out.write(chunk)
        if received != size or digest.hexdigest() != sha256:
            partial.unlink(missing_ok=True)
            raise ValueError(f"artifact {artifact_id} failed its size or checksum check")
        partial.replace(dest)
        return dest

    def report(self, job_id: str, result: JobResult) -> None:
        payload: dict[str, Any] = result.model_dump(mode="json")
        _check(self.http.post(f"/v1/node/jobs/{job_id}/result", json=payload))


def _check_stream(response: httpx.Response) -> None:
    if not response.is_success:
        response.read()
        _check(response)

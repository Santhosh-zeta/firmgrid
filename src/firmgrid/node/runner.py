"""Runs one leased job on one board, from download to result."""

from __future__ import annotations

import shutil
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

from pydantic import ValidationError

from firmgrid.client import NodeClient
from firmgrid.node.config import BoardConfig
from firmgrid.node.flasher import Flasher, FlashError, Image
from firmgrid.node.serial_steps import StepRunner, Transport
from firmgrid.protocol import LeaseResponse
from firmgrid.results import JobResult, JobStatus, truncate_log
from firmgrid.spec import JobSpec

TransportFactory = Callable[[BoardConfig, int], Transport]


class JobRunner:
    def __init__(
        self,
        client: NodeClient,
        flasher: Flasher,
        open_transport: TransportFactory,
        work_dir: Path,
    ) -> None:
        self._client = client
        self._flasher = flasher
        self._open = open_transport
        self._work_dir = work_dir

    def run(self, lease: LeaseResponse, board: BoardConfig) -> JobResult:
        started = time.monotonic()
        result = self._run(lease, board)
        return result.model_copy(update={"duration_s": round(time.monotonic() - started, 3)})

    def _run(self, lease: LeaseResponse, board: BoardConfig) -> JobResult:
        try:
            spec = JobSpec.model_validate(lease.spec)
        except ValidationError as exc:
            return JobResult(status=JobStatus.ERROR, summary=f"node rejected the spec: {exc}")
        if spec.board != board.family:
            return JobResult(
                status=JobStatus.ERROR,
                summary=f"job is for {spec.board} but board {board.id} is {board.family}",
            )

        self._work_dir.mkdir(parents=True, exist_ok=True)
        job_dir = Path(tempfile.mkdtemp(prefix=f"{lease.job_id}-", dir=self._work_dir))
        try:
            by_name = {a.name: a for a in lease.artifacts}
            images: list[Image] = []
            for image in spec.flash:
                art = by_name.get(image.artifact)
                if art is None:
                    return JobResult(
                        status=JobStatus.ERROR,
                        summary=f"lease is missing artifact {image.artifact!r}",
                    )
                # The file name on disk is our own, never the one the project chose.
                dest = job_dir / f"image-{len(images)}.bin"
                try:
                    self._client.download(art.id, dest, sha256=art.sha256, size=art.size)
                except ValueError as exc:
                    return JobResult(status=JobStatus.ERROR, summary=str(exc))
                images.append(Image(path=dest, offset=image.offset))

            try:
                flash_log = self._flasher.flash(board.family, board.port, images)
            except FlashError as exc:
                return JobResult(status=JobStatus.ERROR, summary=f"flashing failed: {exc}")

            try:
                transport = self._open(board, spec.baud)
            except Exception as exc:
                return JobResult(
                    status=JobStatus.ERROR, summary=f"could not open {board.port}: {exc}"
                )
            try:
                steps = StepRunner(transport, spec)
                status, results, summary = steps.run()
                log = steps.transcript
            finally:
                close = getattr(transport, "close", None)
                if close:
                    close()
            return JobResult(
                status=status,
                steps=results,
                summary=summary,
                log=truncate_log(f"--- flash ---\n{flash_log.strip()}\n--- serial ---\n{log}"),
            )
        finally:
            shutil.rmtree(job_dir, ignore_errors=True)

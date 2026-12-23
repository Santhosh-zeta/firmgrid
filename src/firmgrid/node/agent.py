"""The node agent's main loop: heartbeat, lease, run, report."""

from __future__ import annotations

import logging
import signal
import threading
import time

import httpx

from firmgrid import __version__
from firmgrid.client import ApiError, NodeClient
from firmgrid.node.config import BoardConfig, NodeConfig
from firmgrid.node.flasher import EsptoolFlasher, Flasher
from firmgrid.node.power import PowerControl, PowerError, UhubctlPower
from firmgrid.node.runner import JobRunner, TransportFactory
from firmgrid.protocol import BoardInfo, HeartbeatRequest, LeaseResponse
from firmgrid.results import JobResult, JobStatus

log = logging.getLogger("firmgrid.node")

HEARTBEAT_EVERY_S = 30


def _serial_transport(board: BoardConfig, baud: int):  # pragma: no cover - needs hardware
    from firmgrid.node.transport import SerialTransport

    return SerialTransport(board.port, baud, reset=board.reset)


def default_flasher(config: NodeConfig) -> Flasher:
    if config.sandbox is None:
        return EsptoolFlasher()
    from firmgrid.node.sandbox import ContainerFlasher

    return ContainerFlasher(config.sandbox.runtime, config.sandbox.image)


class NodeAgent:
    def __init__(
        self,
        config: NodeConfig,
        *,
        client: NodeClient | None = None,
        flasher: Flasher | None = None,
        open_transport: TransportFactory | None = None,
        power: PowerControl | None = None,
    ) -> None:
        self.config = config
        self.power = power or UhubctlPower()
        self.client = client or NodeClient(config.coordinator, config.token())
        self.runner = JobRunner(
            self.client,
            flasher or default_flasher(config),
            open_transport or _serial_transport,
            config.work_dir,
        )
        self._stop = threading.Event()
        # None until the first heartbeat. A monotonic clock can start near zero
        # right after boot, so comparing against 0.0 would skip the first one.
        self._last_heartbeat: float | None = None

    def stop(self, *_: object) -> None:
        log.info("stopping after the current job")
        self._stop.set()

    def heartbeat(self) -> None:
        self.client.heartbeat(
            HeartbeatRequest(
                agent_version=__version__,
                boards=[BoardInfo(id=b.id, family=b.family) for b in self.config.boards],
                accept_projects=self.config.accept_projects,
            )
        )
        self._last_heartbeat = time.monotonic()

    def run_once(self) -> bool:
        """Lease and run at most one job. Returns True if a job ran."""
        if (
            self._last_heartbeat is None
            or time.monotonic() - self._last_heartbeat >= HEARTBEAT_EVERY_S
        ):
            self.heartbeat()
        lease = self.client.lease([b.id for b in self.config.boards])
        if lease is None:
            return False
        board = next((b for b in self.config.boards if b.id == lease.board_id), None)
        if board is None:
            result = JobResult(status=JobStatus.ERROR, summary=f"unknown board {lease.board_id}")
        else:
            log.info("running %s for %s on %s", lease.job_id, lease.project, board.id)
            result = self._run_on(lease, board)
        self.client.report(lease.job_id, result)
        log.info("%s finished: %s (%s)", lease.job_id, result.status, result.summary)
        if board is not None and board.power and result.status is JobStatus.ERROR:
            # Leave the board fresh for the next job after an infrastructure error.
            try:
                self.power.cycle(board)
            except PowerError as exc:
                log.warning("power cycle of %s after an error failed: %s", board.id, exc)
        return True

    def _run_on(self, lease: LeaseResponse, board: BoardConfig) -> JobResult:
        if board.power:
            try:
                self.power.cycle(board)
            except PowerError as exc:
                return JobResult(status=JobStatus.ERROR, summary=f"power cycle failed: {exc}")
        try:
            return self.runner.run(lease, board)
        except Exception as exc:  # a node bug must not leave the job hanging
            log.exception("job %s crashed the runner", lease.job_id)
            return JobResult(status=JobStatus.ERROR, summary=f"node error: {exc}")

    def run_forever(self) -> None:
        signal.signal(signal.SIGTERM, self.stop)
        signal.signal(signal.SIGINT, self.stop)
        log.info(
            "node agent %s serving %d board(s) for %s",
            __version__,
            len(self.config.boards),
            self.config.coordinator,
        )
        backoff = self.config.poll_interval_s
        while not self._stop.is_set():
            try:
                ran = self.run_once()
                backoff = self.config.poll_interval_s
                if ran:
                    continue
            except (httpx.HTTPError, ApiError) as exc:
                log.warning("coordinator unreachable or refused: %s", exc)
                backoff = min(backoff * 2, 300)
            self._stop.wait(backoff)

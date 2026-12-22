"""Runs a job's serial steps against a board.

The engine talks to a :class:`Transport`, so tests can use a fake board and
the real node uses :class:`firmgrid.node.transport.SerialTransport`.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Protocol

from firmgrid.results import JobStatus, StepResult, StepStatus
from firmgrid.spec import JobSpec, Step

# Only this much recent output is searched for an `expect` or `fail_on` match.
# Output older than this is still kept in the transcript.
SEARCH_WINDOW = 64 * 1024
READ_SLICE_S = 0.05


class Transport(Protocol):
    def read(self, timeout_s: float) -> bytes:
        """Return whatever bytes arrive within ``timeout_s`` (possibly none)."""

    def write(self, data: bytes) -> None: ...

    def pulse_reset(self) -> None: ...


class StepRunner:
    def __init__(
        self,
        transport: Transport,
        spec: JobSpec,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._t = transport
        self._spec = spec
        self._clock = clock
        self._sleep = sleep
        self._transcript = bytearray()
        self._window = bytearray()
        # Position in the window from which the next `expect` searches, so a
        # line printed before a `send` cannot satisfy the expect after it.
        self._cursor = 0
        self._deadline = 0.0

    @property
    def transcript(self) -> str:
        return self._transcript.decode("utf-8", errors="replace")

    def run(self) -> tuple[JobStatus, list[StepResult], str]:
        """Run every step. Returns (status, per-step results, summary)."""
        self._deadline = self._clock() + self._spec.timeout_s
        results: list[StepResult] = []
        status, summary = JobStatus.PASSED, f"all {len(self._spec.steps)} steps passed"

        for index, step in enumerate(self._spec.steps):
            started = self._clock()
            ok, detail = self._run_step(step)
            results.append(
                StepResult(
                    index=index,
                    description=step.describe(),
                    status=StepStatus.PASSED if ok else StepStatus.FAILED,
                    elapsed_s=round(self._clock() - started, 3),
                    detail=detail,
                )
            )
            if not ok:
                status = JobStatus.FAILED
                summary = f"step {index + 1} ({step.describe()}) failed: {detail}"
                for later, rest in enumerate(self._spec.steps[index + 1 :], start=index + 1):
                    results.append(
                        StepResult(
                            index=later, description=rest.describe(), status=StepStatus.SKIPPED
                        )
                    )
                break
        return status, results, summary

    # -- steps ---------------------------------------------------------------

    def _run_step(self, step: Step) -> tuple[bool, str | None]:
        if self._clock() >= self._deadline:
            return False, f"job timeout of {self._spec.timeout_s}s reached"
        action = step.action
        if action == "reset":
            self._mark()
            self._t.pulse_reset()
            return self._check_fail_patterns()
        if action == "send" and step.send is not None:
            self._mark()
            self._t.write(step.send.encode("utf-8"))
            return True, None
        if action == "wait_s" and step.wait_s is not None:
            end = min(self._clock() + step.wait_s, self._deadline)
            while self._clock() < end:
                self._pump(min(READ_SLICE_S, end - self._clock()))
                failed = self._check_fail_patterns()
                if not failed[0]:
                    return failed
            return True, None
        if step.expect is None:  # pragma: no cover - the spec validator prevents this
            raise ValueError(f"step has no action: {step!r}")
        return self._expect(step.expect, step.timeout_s)

    def _expect(self, text: str, timeout_s: float) -> tuple[bool, str | None]:
        needle = text.encode("utf-8")
        end = min(self._clock() + timeout_s, self._deadline)
        while True:
            failed = self._check_fail_patterns()
            if not failed[0]:
                return failed
            found = self._window.find(needle, self._cursor)
            if found != -1:
                self._cursor = found + len(needle)
                return True, None
            now = self._clock()
            if now >= end:
                which = "job timeout" if end == self._deadline else f"{timeout_s}s"
                return False, f"{text!r} not seen within {which}"
            self._pump(min(READ_SLICE_S, end - now))

    # -- serial bookkeeping ----------------------------------------------------

    def _pump(self, timeout_s: float) -> None:
        data = self._t.read(max(timeout_s, 0.0))
        if not data:
            if timeout_s > 0:
                self._sleep(0)  # yield; real transports block inside read()
            return
        self._transcript.extend(data)
        self._window.extend(data)
        overflow = len(self._window) - SEARCH_WINDOW
        if overflow > 0:
            del self._window[:overflow]
            self._cursor = max(0, self._cursor - overflow)

    def _mark(self) -> None:
        """Read what is waiting, then start the next `expect` after it."""
        self._pump(0)
        self._cursor = len(self._window)

    def _check_fail_patterns(self) -> tuple[bool, str | None]:
        for pattern in self._spec.fail_on:
            if pattern.encode("utf-8") in self._window:
                return False, f"board printed fail pattern {pattern!r}"
        return True, None

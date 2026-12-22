"""A simulated board, so anyone can run a node and the whole job loop with no hardware.

Enable it with ``firmgrid node run --simulate``. Each board in the node config
then answers from its ``simulate`` section instead of a serial port, and
flashing is skipped. Artifacts are still downloaded and checksum-verified, so
the coordinator, the protocol and the step engine are exercised for real.
"""

from __future__ import annotations

import time
from pathlib import Path

from firmgrid.node.config import BoardConfig
from firmgrid.node.flasher import Image


class SimulatedBoard:
    """Answers ``reset`` and received text the way the node config says."""

    def __init__(self, on_reset: str = "", replies: dict[str, str] | None = None) -> None:
        self._on_reset = on_reset.encode("utf-8")
        self._replies = {k: v.encode("utf-8") for k, v in (replies or {}).items()}
        self._pending = bytearray()
        self._received = bytearray()

    def read(self, timeout_s: float) -> bytes:
        if self._pending:
            data = bytes(self._pending)
            self._pending.clear()
            return data
        if timeout_s > 0:
            time.sleep(timeout_s)
        return b""

    def write(self, data: bytes) -> None:
        self._received.extend(data)
        text = self._received.decode("utf-8", errors="replace")
        for trigger, reply in self._replies.items():
            if text.endswith(trigger):
                self._pending.extend(reply)
                self._received.clear()
                break

    def pulse_reset(self) -> None:
        self._received.clear()
        self._pending.extend(self._on_reset)

    def close(self) -> None:
        self._pending.clear()


class SimulatedFlasher:
    """Pretends to flash: checks the files exist and reports what it would write."""

    def flash(self, family: str, port: str, images: list[Image]) -> str:
        lines = [f"simulated flash of {len(images)} image(s) to {family} on {port}"]
        for image in sorted(images, key=lambda i: i.offset):
            size = Path(image.path).stat().st_size
            lines.append(f"  {image.offset:#08x}: {size} bytes")
        return "\n".join(lines)


def simulated_transport(board: BoardConfig, baud: int) -> SimulatedBoard:
    sim = board.simulate
    if sim is None:
        return SimulatedBoard()
    return SimulatedBoard(on_reset=sim.on_reset, replies=sim.replies)

"""USB power cycling, so a board that hangs or drops off the bus can recover.

Uses uhubctl, which switches power on individual ports of hubs that support
per-port power switching (the Raspberry Pi 4 and 5 root hubs do, for all ports
together). The command is a fixed argument list; hub and port values come only
from the volunteer's node config and are validated there.
"""

from __future__ import annotations

import subprocess
import time
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from firmgrid.node.config import BoardConfig

POWER_TIMEOUT_S = 30
PORT_RETURN_TIMEOUT_S = 15


class PowerError(RuntimeError):
    """The board could not be power-cycled, or did not come back."""


class PowerControl(Protocol):
    def cycle(self, board: BoardConfig) -> None: ...


class UhubctlPower:
    def __init__(
        self,
        binary: str = "uhubctl",
        *,
        sleep: Callable[[float], None] = time.sleep,
        port_exists: Callable[[str], bool] = lambda p: Path(p).exists(),
    ) -> None:
        self._binary = binary
        self._sleep = sleep
        self._port_exists = port_exists

    def command(self, board: BoardConfig) -> list[str]:
        if board.power is None:
            raise PowerError(f"board {board.id} has no power section")
        return [
            self._binary,
            "--location",
            board.power.hub,
            "--ports",
            str(board.power.port),
            "--action",
            "cycle",
            "--delay",
            f"{board.power.off_s:g}",
        ]

    def cycle(self, board: BoardConfig) -> None:
        try:
            done = subprocess.run(
                self.command(board),
                capture_output=True,
                text=True,
                timeout=POWER_TIMEOUT_S,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise PowerError(f"uhubctl did not finish within {POWER_TIMEOUT_S}s") from exc
        except OSError as exc:
            raise PowerError(f"could not start uhubctl: {exc}") from exc
        if done.returncode != 0:
            tail = (done.stderr or done.stdout or "").strip().splitlines()[-3:]
            raise PowerError(f"uhubctl exited with {done.returncode}: {' '.join(tail)}")
        self._wait_for_port(board)

    def _wait_for_port(self, board: BoardConfig) -> None:
        """After power returns the board re-enumerates; wait for its serial port."""
        waited = 0.0
        while not self._port_exists(board.port):
            if waited >= PORT_RETURN_TIMEOUT_S:
                raise PowerError(
                    f"{board.port} did not come back within {PORT_RETURN_TIMEOUT_S}s "
                    "after the power cycle"
                )
            self._sleep(0.5)
            waited += 0.5

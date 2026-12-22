"""Writes firmware images to a board.

Flashers run a fixed tool with an argument list built here. Nothing a job sends
is ever passed to a shell or used as a command name: a job can only choose
which verified files go to which validated offsets.
"""

from __future__ import annotations

import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from firmgrid.boards import get_family

FLASH_TIMEOUT_S = 240


class FlashError(RuntimeError):
    """The board could not be flashed. Reported as an infrastructure error."""


@dataclass(frozen=True)
class Image:
    path: Path
    offset: int


class Flasher(Protocol):
    def flash(self, family: str, port: str, images: list[Image]) -> str:
        """Flash the images and return the tool's output."""


class EsptoolFlasher:
    def __init__(self, baud: int = 460800, python: str = sys.executable) -> None:
        self._baud = baud
        self._python = python

    def command(self, family: str, port: str, images: list[Image]) -> list[str]:
        chip = get_family(family).esptool_chip
        cmd = [
            self._python,
            "-m",
            "esptool",
            "--chip",
            chip,
            "--port",
            port,
            "--baud",
            str(self._baud),
            "--before",
            "default_reset",
            "--after",
            "hard_reset",
            "write_flash",
        ]
        for image in sorted(images, key=lambda i: i.offset):
            cmd += [hex(image.offset), str(image.path)]
        return cmd

    def flash(self, family: str, port: str, images: list[Image]) -> str:
        cmd = self.command(family, port, images)
        try:
            done = subprocess.run(
                cmd, capture_output=True, text=True, timeout=FLASH_TIMEOUT_S, check=False
            )
        except subprocess.TimeoutExpired as exc:
            raise FlashError(f"esptool did not finish within {FLASH_TIMEOUT_S}s") from exc
        except OSError as exc:
            raise FlashError(f"could not start esptool: {exc}") from exc
        output = (done.stdout or "") + (done.stderr or "")
        if done.returncode != 0:
            tail = "\n".join(output.strip().splitlines()[-8:])
            raise FlashError(f"esptool exited with {done.returncode}:\n{tail}")
        return output

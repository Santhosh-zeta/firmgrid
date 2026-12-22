"""Runs the flashing tool inside a container that can reach only one USB device.

Without a sandbox, esptool runs as the node user. With one, it runs in a
podman or docker container that has no network, a read-only filesystem, no
Linux capabilities, the job's firmware mounted read-only, and exactly one
device: the serial port of the board being flashed. A bug in esptool, or a
crafted firmware file that tripped one, then has nowhere to go.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from firmgrid.boards import get_family
from firmgrid.node.flasher import FLASH_TIMEOUT_S, FlashError, Image

CONTAINER_IMAGE_DIR = "/firmware"


class ContainerFlasher:
    def __init__(self, runtime: str, image: str, baud: int = 460800) -> None:
        if runtime not in ("podman", "docker"):
            raise ValueError("the sandbox runtime must be podman or docker")
        self._runtime = runtime
        self._image = image
        self._baud = baud

    def command(self, family: str, port: str, images: list[Image]) -> list[str]:
        if not images:
            raise FlashError("nothing to flash")
        job_dir = images[0].path.parent
        if any(image.path.parent != job_dir for image in images):
            raise FlashError("all images must be in one job directory")
        device = os.path.realpath(port)
        cmd = [
            self._runtime,
            "run",
            "--rm",
            "--network=none",
            "--read-only",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--pids-limit=64",
            "--memory=256m",
            f"--device={device}:{device}",
            "--volume",
            f"{job_dir}:{CONTAINER_IMAGE_DIR}:ro",
        ]
        if self._runtime == "podman":
            cmd.append("--group-add=keep-groups")  # keep the dialout group for the port
        cmd += [
            self._image,
            "--chip",
            get_family(family).esptool_chip,
            "--port",
            device,
            "--baud",
            str(self._baud),
            "--before",
            "default_reset",
            "--after",
            "hard_reset",
            "write_flash",
        ]
        for image in sorted(images, key=lambda i: i.offset):
            cmd += [hex(image.offset), f"{CONTAINER_IMAGE_DIR}/{Path(image.path).name}"]
        return cmd

    def flash(self, family: str, port: str, images: list[Image]) -> str:
        cmd = self.command(family, port, images)
        try:
            done = subprocess.run(
                cmd, capture_output=True, text=True, timeout=FLASH_TIMEOUT_S + 60, check=False
            )
        except subprocess.TimeoutExpired as exc:
            raise FlashError(
                f"the sandboxed flash did not finish within {FLASH_TIMEOUT_S}s"
            ) from exc
        except OSError as exc:
            raise FlashError(f"could not start {self._runtime}: {exc}") from exc
        output = (done.stdout or "") + (done.stderr or "")
        if done.returncode != 0:
            tail = "\n".join(output.strip().splitlines()[-8:])
            raise FlashError(f"sandboxed esptool exited with {done.returncode}:\n{tail}")
        return output

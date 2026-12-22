"""Serial transport for a real board, built on pyserial."""

from __future__ import annotations

import time
from types import TracebackType


class SerialTransport:
    """Wraps a pyserial port with the small interface the step runner needs."""

    def __init__(self, port: str, baud: int, *, reset: str = "rts") -> None:
        import serial  # imported here so the coordinator never needs pyserial

        self._reset_mode = reset
        self._serial = serial.Serial()
        self._serial.port = port
        self._serial.baudrate = baud
        self._serial.timeout = 0
        # Keep the board out of reset and out of download mode while opening.
        self._serial.dtr = False
        self._serial.rts = False
        self._serial.open()

    def read(self, timeout_s: float) -> bytes:
        self._serial.timeout = timeout_s
        waiting = self._serial.in_waiting
        return self._serial.read(waiting or 1)

    def write(self, data: bytes) -> None:
        self._serial.write(data)
        self._serial.flush()

    def pulse_reset(self) -> None:
        """Reset through the usual auto-reset wiring: RTS drives EN low.

        DTR stays low so the chip boots the app, not the ROM downloader.
        Boards wired differently set ``reset: none`` in the node config.
        """
        if self._reset_mode == "none":
            return
        self._serial.dtr = False
        self._serial.rts = True
        time.sleep(0.1)
        self._serial.rts = False
        time.sleep(0.05)

    def close(self) -> None:
        self._serial.close()

    def __enter__(self) -> SerialTransport:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

"""Board families FirmGrid knows how to flash and talk to.

A *family* is what a job asks for (``esp32-s3``). A node maps each physical
board it hosts to one family in its config file. Adding a family means adding
an entry here and, if it needs a new flasher, a flasher in ``firmgrid.node.flasher``.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class BoardFamily:
    name: str
    flasher: str
    """Which flasher handles this family. Only ``esptool`` exists in v0.1."""
    esptool_chip: str
    """The ``--chip`` value esptool expects."""
    max_flash_bytes: int
    """Upper bound for any flash write, used to reject bad offsets early."""


_MIB = 1024 * 1024

FAMILIES: dict[str, BoardFamily] = {
    f.name: f
    for f in (
        BoardFamily("esp32", "esptool", "esp32", 16 * _MIB),
        BoardFamily("esp32-s2", "esptool", "esp32s2", 16 * _MIB),
        BoardFamily("esp32-s3", "esptool", "esp32s3", 32 * _MIB),
        BoardFamily("esp32-c3", "esptool", "esp32c3", 16 * _MIB),
        BoardFamily("esp32-c6", "esptool", "esp32c6", 16 * _MIB),
    )
}

# USB vendor/product IDs seen on common dev boards. A bridge chip (CP210x,
# CH340, FTDI) does not reveal which microcontroller sits behind it, so these
# are hints for `firmgrid node discover`, never a substitute for the node config.
USB_HINTS: dict[tuple[int, int], str] = {
    (0x303A, 0x1001): "Espressif native USB (ESP32-S3/C3/C6)",
    (0x303A, 0x0002): "Espressif native USB (ESP32-S2)",
    (0x10C4, 0xEA60): "Silicon Labs CP210x bridge",
    (0x1A86, 0x7523): "WCH CH340 bridge",
    (0x1A86, 0x55D4): "WCH CH9102 bridge",
    (0x0403, 0x6001): "FTDI FT232 bridge",
    (0x0403, 0x6010): "FTDI FT2232 bridge",
}


def get_family(name: str) -> BoardFamily:
    try:
        return FAMILIES[name]
    except KeyError:
        known = ", ".join(sorted(FAMILIES))
        raise ValueError(f"unknown board family {name!r}; known families: {known}") from None

"""Lists serial devices so a volunteer can write their node config."""

from __future__ import annotations

from dataclasses import dataclass

from firmgrid.boards import USB_HINTS


@dataclass(frozen=True)
class SerialDevice:
    device: str
    stable_path: str | None
    description: str
    hint: str | None
    serial_number: str | None


def list_devices() -> list[SerialDevice]:  # pragma: no cover - reads the host's USB bus
    from pathlib import Path

    from serial.tools import list_ports

    by_id: dict[str, str] = {}
    by_id_dir = Path("/dev/serial/by-id")
    if by_id_dir.is_dir():
        for link in by_id_dir.iterdir():
            by_id[str(link.resolve())] = str(link)

    devices = []
    for port in sorted(list_ports.comports(), key=lambda p: p.device):
        if port.vid is None:
            continue  # built-in UARTs, not USB boards
        devices.append(
            SerialDevice(
                device=port.device,
                stable_path=by_id.get(port.device),
                description=port.description or "",
                hint=USB_HINTS.get((port.vid, port.pid)),
                serial_number=port.serial_number,
            )
        )
    return devices

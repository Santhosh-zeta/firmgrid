from __future__ import annotations

from dataclasses import dataclass, field

import pytest
from fastapi.testclient import TestClient

from firmgrid.coordinator.app import create_app
from firmgrid.coordinator.db import Database

SPEC = {
    "board": "esp32-s3",
    "timeout_s": 60,
    "flash": [
        {"artifact": "bootloader.bin", "offset": "0x0"},
        {"artifact": "app.bin", "offset": "0x10000"},
    ],
    "steps": [
        {"reset": True},
        {"expect": "boot: ready", "timeout_s": 5},
        {"send": "ping\n"},
        {"expect": "pong", "timeout_s": 5},
    ],
}


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


@dataclass
class FakeBoard:
    """A pretend board. ``script`` maps an input (or 'reset') to the output it causes."""

    clock: FakeClock
    script: dict[str, bytes] = field(default_factory=dict)
    pending: bytearray = field(default_factory=bytearray)
    written: bytearray = field(default_factory=bytearray)
    resets: int = 0
    closed: bool = False

    def read(self, timeout_s: float) -> bytes:
        if self.pending:
            data = bytes(self.pending)
            self.pending.clear()
            return data
        self.clock.now += max(timeout_s, 0.001)
        return b""

    def write(self, data: bytes) -> None:
        self.written.extend(data)
        self.pending.extend(self.script.get(data.decode(), b""))

    def pulse_reset(self) -> None:
        self.resets += 1
        self.pending.extend(self.script.get("reset", b""))

    def close(self) -> None:
        self.closed = True


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def spec_dict() -> dict:
    return {**SPEC, "flash": [dict(f) for f in SPEC["flash"]], "steps": list(SPEC["steps"])}


@dataclass
class World:
    api: TestClient
    db: Database
    project_token: str
    other_project_token: str
    node_token: str


@pytest.fixture
def world(tmp_path) -> World:
    app = create_app(tmp_path / "fg.db", tmp_path / "artifacts")
    db = app.state.coordinator.db
    _, project_token = db.create_project("coldguard")
    _, other = db.create_project("someone-else")
    _, node_token = db.create_node("pi-1", owner="sano")
    return World(TestClient(app), db, project_token, other, node_token)


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}

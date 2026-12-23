"""The node agent end to end, against a real coordinator app and a fake board."""

import pytest

from firmgrid.client import NodeClient, ProjectClient
from firmgrid.node.agent import NodeAgent
from firmgrid.node.config import NodeConfig
from firmgrid.node.flasher import EsptoolFlasher, FlashError, Image
from firmgrid.protocol import SubmitJobRequest
from firmgrid.results import JobStatus
from tests.conftest import FakeBoard, FakeClock


class FakeFlasher:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.calls: list[tuple[str, str, list[Image]]] = []

    def flash(self, family, port, images):
        self.calls.append((family, port, images))
        if self.fail:
            raise FlashError("no response from chip")
        return "Hash of data verified."


def _setup(world, tmp_path, spec_dict, board_script, flasher=None):
    project = ProjectClient("http://test", world.project_token, http=world.api)
    ids = {}
    for name, data in (("bootloader.bin", b"\x01" * 64), ("app.bin", b"\x02" * 128)):
        path = tmp_path / name
        path.write_bytes(data)
        ids[name] = project.upload(path).id
    job = project.submit(SubmitJobRequest(spec=spec_dict, artifacts=ids))

    # The node and project share one TestClient here, so give the node its own.
    from fastapi.testclient import TestClient

    node_http = TestClient(world.api.app)
    config = NodeConfig(
        coordinator="http://localhost",
        work_dir=tmp_path / "work",
        boards=[{"id": "s3-a", "family": "esp32-s3", "port": "/dev/ttyACM0"}],
    )
    clock = FakeClock()
    board = FakeBoard(clock, board_script)
    flasher = flasher or FakeFlasher()
    agent = NodeAgent(
        config,
        client=NodeClient("http://test", world.node_token, http=node_http),
        flasher=flasher,
        open_transport=lambda b, baud: board,
    )
    return project, job, agent, board, flasher


def test_agent_runs_a_job_and_reports(world, tmp_path, spec_dict):
    project, job, agent, board, flasher = _setup(
        world, tmp_path, spec_dict, {"reset": b"boot: ready\n", "ping\n": b"pong\n"}
    )
    assert agent.run_once() is True
    view = project.get(job.id)
    assert view.status is JobStatus.PASSED, view.result
    assert "pong" in view.result.log
    family, port, images = flasher.calls[0]
    assert (family, port) == ("esp32-s3", "/dev/ttyACM0")
    assert [i.offset for i in images] == [0x0, 0x10000]
    assert all(i.path.name.startswith("image-") for i in images)
    assert board.closed
    assert not any((tmp_path / "work").iterdir())  # job files cleaned up
    assert agent.run_once() is False  # nothing left


def test_firmware_failure_is_failed(world, tmp_path, spec_dict):
    spec_dict["steps"][-1] = {"expect": "pong", "timeout_s": 0.2}
    project, job, agent, *_ = _setup(world, tmp_path, spec_dict, {"reset": b"boot: ready\n"})
    agent.run_once()
    view = project.get(job.id)
    assert view.status is JobStatus.FAILED
    assert view.result.steps[-1].status == "failed"


def test_flash_failure_is_an_infrastructure_error(world, tmp_path, spec_dict):
    project, job, agent, *_ = _setup(world, tmp_path, spec_dict, {}, flasher=FakeFlasher(True))
    agent.run_once()
    view = project.get(job.id)
    assert view.status is JobStatus.ERROR
    assert "flashing failed" in view.result.summary


def test_corrupted_download_is_refused(world, tmp_path, spec_dict):
    project, job, agent, *_ = _setup(world, tmp_path, spec_dict, {})
    # Tamper with the stored artifact after upload.
    row = world.db.one("SELECT path FROM artifacts LIMIT 1")
    with open(row["path"], "r+b") as fh:
        fh.write(b"\xff")
    agent.run_once()
    view = project.get(job.id)
    assert view.status is JobStatus.ERROR
    assert "checksum" in view.result.summary


def test_esptool_command_is_an_argument_list(tmp_path):
    cmd = EsptoolFlasher(python="python3").command(
        "esp32-s3",
        "/dev/ttyACM0",
        [Image(tmp_path / "b.bin", 0x10000), Image(tmp_path / "a.bin", 0x0)],
    )
    assert cmd[:7] == ["python3", "-m", "esptool", "--chip", "esp32s3", "--port", "/dev/ttyACM0"]
    assert cmd[-4:] == ["0x0", str(tmp_path / "a.bin"), "0x10000", str(tmp_path / "b.bin")]


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"coordinator": "http://evil.example"}, "https"),
        ({"boards": [{"id": "A", "family": "esp32", "port": "/dev/x"}]}, "lowercase"),
        (
            {
                "boards": [
                    {"id": "a", "family": "esp32", "port": "/dev/x"},
                    {"id": "b", "family": "esp32", "port": "/dev/x"},
                ]
            },
            "share one serial port",
        ),
    ],
)
def test_node_config_validation(change, message):
    base = {
        "coordinator": "https://grid.example.org",
        "boards": [{"id": "a", "family": "esp32", "port": "/dev/ttyUSB0"}],
    }
    with pytest.raises(ValueError, match=message):
        NodeConfig.model_validate({**base, **change})


def test_node_config_expands_home(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("FIRMGRID_NODE_TOKEN", raising=False)
    (tmp_path / "tok").write_text("fgn_secret\n")
    config = NodeConfig.model_validate(
        {
            "coordinator": "https://grid.example.org",
            "token_file": "~/tok",
            "work_dir": "~/work",
            "boards": [{"id": "a", "family": "esp32", "port": "/dev/ttyUSB0"}],
        }
    )
    assert config.work_dir == tmp_path / "work"
    assert config.token() == "fgn_secret"
    monkeypatch.setenv("FIRMGRID_NODE_TOKEN", "fgn_env")
    assert config.token() == "fgn_env"


def test_example_node_config_is_valid():
    from pathlib import Path

    from firmgrid.node.config import load_node_config

    load_node_config(Path(__file__).parent.parent / "examples" / "node.example.yaml")


def test_first_run_heartbeats_even_right_after_boot(world, tmp_path, spec_dict, monkeypatch):
    # On a freshly booted Pi or CI runner the monotonic clock is close to zero.
    monkeypatch.setattr("firmgrid.node.agent.time.monotonic", lambda: 5.0)
    project, job, agent, *_ = _setup(
        world, tmp_path, spec_dict, {"reset": b"boot: ready\n", "ping\n": b"pong\n"}
    )
    assert agent.run_once() is True
    assert project.get(job.id).status is JobStatus.PASSED

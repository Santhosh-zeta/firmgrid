import pytest
from fastapi.testclient import TestClient

from firmgrid.client import NodeClient, ProjectClient
from firmgrid.node.agent import NodeAgent
from firmgrid.node.config import BoardConfig, NodeConfig
from firmgrid.node.power import PowerError, UhubctlPower
from firmgrid.protocol import SubmitJobRequest
from firmgrid.results import JobStatus
from tests.conftest import FakeBoard, FakeClock
from tests.test_node import FakeFlasher

BOARD = {
    "id": "s3-a",
    "family": "esp32-s3",
    "port": "/dev/ttyACM0",
    "power": {"hub": "1-1", "port": 2},
}


def test_uhubctl_command():
    cmd = UhubctlPower().command(BoardConfig.model_validate(BOARD))
    assert cmd == [
        "uhubctl",
        "--location",
        "1-1",
        "--ports",
        "2",
        "--action",
        "cycle",
        "--delay",
        "2",
    ]


@pytest.mark.parametrize("hub", ["1-1; reboot", "../x", "", "1-1 -a off"])
def test_hub_location_is_validated(hub):
    with pytest.raises(ValueError, match="uhubctl location"):
        BoardConfig.model_validate({**BOARD, "power": {"hub": hub, "port": 1}})


def test_waits_for_the_port_to_return():
    seen = iter([False, False, True])
    slept = []
    power = UhubctlPower(binary="true", sleep=slept.append, port_exists=lambda _: next(seen))
    power.cycle(BoardConfig.model_validate(BOARD))
    assert slept == [0.5, 0.5]


def test_port_that_never_returns_is_an_error():
    power = UhubctlPower(binary="true", sleep=lambda _: None, port_exists=lambda _: False)
    with pytest.raises(PowerError, match="did not come back"):
        power.cycle(BoardConfig.model_validate(BOARD))


def test_failing_uhubctl_is_an_error():
    power = UhubctlPower(binary="false", port_exists=lambda _: True)
    with pytest.raises(PowerError, match="exited with 1"):
        power.cycle(BoardConfig.model_validate(BOARD))


class FakePower:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.cycled: list[str] = []

    def cycle(self, board):
        self.cycled.append(board.id)
        if self.fail:
            raise PowerError("hub not found")


def _agent(world, tmp_path, spec_dict, power, flasher):
    project = ProjectClient("http://test", world.project_token, http=world.api)
    ids = {}
    for name in ("bootloader.bin", "app.bin"):
        path = tmp_path / name
        path.write_bytes(b"\x01" * 32)
        ids[name] = project.upload(path).id
    job = project.submit(SubmitJobRequest(spec=spec_dict, artifacts=ids))
    clock = FakeClock()
    board = FakeBoard(clock, {"reset": b"boot: ready\n", "ping\n": b"pong\n"})
    agent = NodeAgent(
        NodeConfig(coordinator="http://localhost", work_dir=tmp_path / "w", boards=[BOARD]),
        client=NodeClient("http://test", world.node_token, http=TestClient(world.api.app)),
        flasher=flasher,
        open_transport=lambda b, baud: board,
        power=power,
    )
    return project, job, agent


def test_board_is_cycled_before_each_job(world, tmp_path, spec_dict):
    power = FakePower()
    project, job, agent = _agent(world, tmp_path, spec_dict, power, FakeFlasher())
    agent.run_once()
    assert project.get(job.id).status is JobStatus.PASSED
    assert power.cycled == ["s3-a"]


def test_board_is_cycled_again_after_an_error(world, tmp_path, spec_dict):
    power = FakePower()
    project, job, agent = _agent(world, tmp_path, spec_dict, power, FakeFlasher(fail=True))
    agent.run_once()
    assert project.get(job.id).status is JobStatus.ERROR
    assert power.cycled == ["s3-a", "s3-a"]


def test_failed_power_cycle_is_an_infrastructure_error(world, tmp_path, spec_dict):
    power = FakePower(fail=True)
    project, job, agent = _agent(world, tmp_path, spec_dict, power, FakeFlasher())
    agent.run_once()
    view = project.get(job.id)
    assert view.status is JobStatus.ERROR
    assert "power cycle failed" in view.result.summary

from fastapi.testclient import TestClient

from firmgrid.client import NodeClient, ProjectClient
from firmgrid.node.agent import NodeAgent
from firmgrid.node.config import load_node_config
from firmgrid.node.simulator import SimulatedBoard, SimulatedFlasher, simulated_transport
from firmgrid.protocol import SubmitJobRequest
from firmgrid.results import JobStatus
from firmgrid.spec import load_spec

EXAMPLES = __import__("pathlib").Path(__file__).parent.parent / "examples"


def test_simulated_board_replies():
    board = SimulatedBoard(on_reset="boot\n", replies={"ping\n": "pong\n"})
    board.pulse_reset()
    assert board.read(0) == b"boot\n"
    board.write(b"pi")
    board.write(b"ng\n")
    assert board.read(0) == b"pong\n"
    board.write(b"other\n")
    assert board.read(0) == b""


def test_example_job_passes_on_the_example_simulated_node(world, tmp_path):
    config = load_node_config(EXAMPLES / "node.simulated.yaml").model_copy(
        update={"work_dir": tmp_path / "work"}
    )
    spec = load_spec(EXAMPLES / "jobs" / "hello-esp32-s3.yaml")
    project = ProjectClient("http://test", world.project_token, http=world.api)
    ids = {}
    for name in spec.artifact_names:
        path = tmp_path / name
        path.write_bytes(b"\x00" * 512)
        ids[name] = project.upload(path).id
    job = project.submit(SubmitJobRequest(spec=spec.model_dump(mode="json"), artifacts=ids))

    agent = NodeAgent(
        config,
        client=NodeClient("http://test", world.node_token, http=TestClient(world.api.app)),
        flasher=SimulatedFlasher(),
        open_transport=simulated_transport,
    )
    assert agent.run_once()
    view = project.get(job.id)
    assert view.status is JobStatus.PASSED, view.result
    assert "simulated flash of 3 image(s)" in view.result.log
    assert "app_main started" in view.result.log

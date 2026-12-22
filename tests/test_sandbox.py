import pytest

from firmgrid.node.agent import default_flasher
from firmgrid.node.config import NodeConfig
from firmgrid.node.flasher import EsptoolFlasher, FlashError, Image
from firmgrid.node.sandbox import ContainerFlasher


def test_container_command_is_locked_down(tmp_path):
    images = [Image(tmp_path / "image-1.bin", 0x10000), Image(tmp_path / "image-0.bin", 0x0)]
    cmd = ContainerFlasher("podman", "localhost/firmgrid-flasher:0.1").command(
        "esp32-s3", "/dev/ttyACM0", images
    )
    for flag in (
        "--network=none",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--device=/dev/ttyACM0:/dev/ttyACM0",
    ):
        assert flag in cmd
    mount = cmd[cmd.index("--volume") + 1]
    assert mount == f"{tmp_path}:/firmware:ro"
    assert cmd[-4:] == ["0x0", "/firmware/image-0.bin", "0x10000", "/firmware/image-1.bin"]
    assert sum(1 for part in cmd if part.startswith("--device")) == 1


def test_device_symlink_is_resolved(tmp_path):
    real = tmp_path / "ttyACM0"
    real.touch()
    link = tmp_path / "by-id-board"
    link.symlink_to(real)
    cmd = ContainerFlasher("docker", "img").command("esp32", str(link), [Image(tmp_path / "a", 0)])
    assert f"--device={real}:{real}" in cmd
    assert "--group-add=keep-groups" not in cmd


def test_images_from_two_directories_are_refused(tmp_path):
    (tmp_path / "x").mkdir()
    with pytest.raises(FlashError, match="one job directory"):
        ContainerFlasher("podman", "img").command(
            "esp32", "/dev/x", [Image(tmp_path / "a", 0), Image(tmp_path / "x" / "b", 0x1000)]
        )


def test_unknown_runtime():
    with pytest.raises(ValueError, match="podman or docker"):
        ContainerFlasher("sh", "img")


def test_config_chooses_the_flasher():
    base = {
        "coordinator": "https://grid.example.org",
        "boards": [{"id": "a", "family": "esp32", "port": "/dev/ttyUSB0"}],
    }
    assert isinstance(default_flasher(NodeConfig.model_validate(base)), EsptoolFlasher)
    sandboxed = NodeConfig.model_validate({**base, "sandbox": {"runtime": "docker"}})
    assert isinstance(default_flasher(sandboxed), ContainerFlasher)
    with pytest.raises(ValueError):
        NodeConfig.model_validate({**base, "sandbox": {"image": "img; rm -rf /"}})

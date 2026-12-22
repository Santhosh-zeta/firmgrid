import pytest
from pydantic import ValidationError

from firmgrid.spec import JobSpec, parse_spec

YAML = """
board: esp32-c3
flash:
  - artifact: firmware.bin
    offset: 0x0
steps:
  - reset: true
  - expect: "hello"
"""


def test_parses_yaml_with_hex_offsets():
    spec = parse_spec(YAML)
    assert spec.board == "esp32-c3"
    assert spec.flash[0].offset == 0
    assert [s.action for s in spec.steps] == ["reset", "expect"]
    assert "Guru Meditation Error" in spec.fail_on


def test_example_spec_is_valid():
    from pathlib import Path

    from firmgrid.spec import load_spec

    examples = Path(__file__).parent.parent / "examples" / "jobs"
    files = sorted(examples.glob("*.yaml"))
    assert files
    for path in files:
        load_spec(path)


def test_spec_dict_roundtrip(spec_dict):
    spec = JobSpec.model_validate(spec_dict)
    again = JobSpec.model_validate(spec.model_dump(mode="json"))
    assert again == spec
    assert spec.artifact_names == ["bootloader.bin", "app.bin"]


@pytest.mark.parametrize(
    "step",
    [
        {},
        {"send": "a", "expect": "b"},
        {"reset": False},
        {"reset": True, "wait_s": 1},
    ],
)
def test_step_needs_exactly_one_action(spec_dict, step):
    spec_dict["steps"] = [step]
    with pytest.raises(ValidationError, match="exactly one"):
        JobSpec.model_validate(spec_dict)


def test_unknown_board(spec_dict):
    spec_dict["board"] = "esp8266"
    with pytest.raises(ValidationError, match="unknown board family"):
        JobSpec.model_validate(spec_dict)


@pytest.mark.parametrize(
    ("flash", "message"),
    [
        ([{"artifact": "a.bin", "offset": "0x10"}], "aligned"),
        ([{"artifact": "a.bin", "offset": "0x4000000"}], "past the end"),
        (
            [{"artifact": "a.bin", "offset": 0}, {"artifact": "b.bin", "offset": 0}],
            "share offset",
        ),
        (
            [{"artifact": "a.bin", "offset": 0}, {"artifact": "a.bin", "offset": 0x1000}],
            "flashed twice",
        ),
        ([{"artifact": "../etc/passwd", "offset": 0}], "artifact names"),
    ],
)
def test_bad_flash_layouts(spec_dict, flash, message):
    spec_dict["flash"] = flash
    with pytest.raises(ValidationError, match=message):
        JobSpec.model_validate(spec_dict)


def test_limits(spec_dict):
    spec_dict["timeout_s"] = 10_000
    with pytest.raises(ValidationError):
        JobSpec.model_validate(spec_dict)
    spec_dict["timeout_s"] = 60
    spec_dict["steps"] = [{"wait_s": 1}] * 201
    with pytest.raises(ValidationError):
        JobSpec.model_validate(spec_dict)


def test_unknown_fields_are_rejected(spec_dict):
    spec_dict["run"] = "rm -rf /"
    with pytest.raises(ValidationError, match="Extra inputs"):
        JobSpec.model_validate(spec_dict)


def test_wrong_version(spec_dict):
    spec_dict["version"] = 2
    with pytest.raises(ValidationError, match="version 1"):
        JobSpec.model_validate(spec_dict)

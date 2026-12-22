"""The job spec: what a project asks a FirmGrid node to do with one board.

A spec is declarative on purpose. A node never runs code that a job sends it:
the only thing a job controls is the firmware that runs *on the board*, and a
list of serial steps (reset, send text, wait, expect text). That keeps the
volunteer's Raspberry Pi safe from the projects it serves. See
docs/SECURITY-MODEL.md.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Annotated, Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from firmgrid.boards import FAMILIES, get_family

SPEC_VERSION = 1

MAX_STEPS = 200
MAX_JOB_TIMEOUT_S = 900
MAX_STEP_TIMEOUT_S = 300
MAX_TEXT = 1024
MAX_IMAGES = 8
MAX_FAIL_PATTERNS = 32

_ARTIFACT_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")

Text = Annotated[str, Field(min_length=1, max_length=MAX_TEXT)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class FlashImage(_Strict):
    """One binary written to flash at an offset."""

    artifact: str = Field(description="Name of an artifact uploaded with the job.")
    offset: int = Field(ge=0, description="Flash offset in bytes. YAML accepts 0x10000.")

    @field_validator("artifact")
    @classmethod
    def _artifact_name(cls, value: str) -> str:
        if not _ARTIFACT_NAME.match(value):
            raise ValueError(
                "artifact names use letters, digits, '.', '_' and '-', start with a letter "
                "or digit, and are at most 128 characters"
            )
        return value

    @field_validator("offset", mode="before")
    @classmethod
    def _parse_offset(cls, value: Any) -> Any:
        if isinstance(value, str):
            return int(value, 0)
        return value


class Step(_Strict):
    """Exactly one action per step.

    - ``reset: true`` pulses the board's reset line.
    - ``send: "text"`` writes text to the serial port. Escapes like ``\\n`` are
      written as given in YAML, so use a double-quoted YAML string for a newline.
    - ``expect: "text"`` waits until the serial output contains the text.
      Matching is a plain substring match, never a regular expression, so a
      job cannot make a node spin on a pathological pattern.
    - ``wait_s: 1.5`` sleeps while still recording serial output.
    """

    reset: bool | None = None
    send: Text | None = None
    expect: Text | None = None
    wait_s: float | None = Field(default=None, gt=0, le=MAX_STEP_TIMEOUT_S)
    timeout_s: float = Field(default=10, gt=0, le=MAX_STEP_TIMEOUT_S)
    name: Annotated[str, Field(max_length=120)] | None = None

    @model_validator(mode="after")
    def _one_action(self) -> Step:
        actions = [
            key
            for key in ("reset", "send", "expect", "wait_s")
            if getattr(self, key) not in (None, False)
        ]
        if len(actions) != 1:
            raise ValueError(
                "each step needs exactly one of reset, send, expect or wait_s "
                f"(got {', '.join(actions) or 'none'})"
            )
        return self

    @property
    def action(self) -> str:
        for key in ("reset", "send", "expect", "wait_s"):
            if getattr(self, key) not in (None, False):
                return key
        raise AssertionError("validated step has no action")  # pragma: no cover

    def describe(self) -> str:
        if self.name:
            return self.name
        if self.action == "reset":
            return "reset board"
        if self.action == "send":
            return f"send {self.send!r}"
        if self.action == "expect":
            return f"expect {self.expect!r}"
        return f"wait {self.wait_s}s"


class JobSpec(_Strict):
    version: int = Field(default=SPEC_VERSION)
    board: str = Field(description="Board family, for example esp32-s3.")
    baud: int = Field(default=115200, ge=1200, le=4_000_000)
    timeout_s: float = Field(default=180, gt=0, le=MAX_JOB_TIMEOUT_S)
    flash: list[FlashImage] = Field(min_length=1, max_length=MAX_IMAGES)
    fail_on: list[Text] = Field(
        default_factory=lambda: ["Guru Meditation Error", "abort() was called", "Backtrace:"],
        max_length=MAX_FAIL_PATTERNS,
        description="Serial text that fails the job at once, at any step.",
    )
    steps: list[Step] = Field(min_length=1, max_length=MAX_STEPS)

    @field_validator("version")
    @classmethod
    def _version(cls, value: int) -> int:
        if value != SPEC_VERSION:
            raise ValueError(f"this FirmGrid understands spec version {SPEC_VERSION} only")
        return value

    @field_validator("board")
    @classmethod
    def _board(cls, value: str) -> str:
        if value not in FAMILIES:
            get_family(value)  # raises with the list of known families
        return value

    @model_validator(mode="after")
    def _offsets(self) -> JobSpec:
        family = get_family(self.board)
        seen: set[int] = set()
        names: set[str] = set()
        for image in self.flash:
            if image.offset >= family.max_flash_bytes:
                raise ValueError(
                    f"offset {image.offset:#x} is past the end of flash for {self.board}"
                )
            if image.offset % 0x1000:
                raise ValueError(f"offset {image.offset:#x} is not aligned to a 4 KiB sector")
            if image.offset in seen:
                raise ValueError(f"two images share offset {image.offset:#x}")
            if image.artifact in names:
                raise ValueError(f"artifact {image.artifact!r} is flashed twice")
            seen.add(image.offset)
            names.add(image.artifact)
        return self

    @property
    def artifact_names(self) -> list[str]:
        return [image.artifact for image in self.flash]


def parse_spec(text: str) -> JobSpec:
    """Parse a spec from YAML text."""
    data = yaml.safe_load(text)
    if not isinstance(data, dict):
        raise ValueError("a job spec must be a YAML mapping")
    return JobSpec.model_validate(data)


def load_spec(path: str | Path) -> JobSpec:
    """Load a spec from a YAML file."""
    return parse_spec(Path(path).read_text(encoding="utf-8"))

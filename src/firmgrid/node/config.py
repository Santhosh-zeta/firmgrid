"""Node configuration, read from a YAML file the volunteer writes."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from firmgrid.boards import FAMILIES, get_family

_BOARD_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
_HUB_LOCATION = re.compile(r"^\d{1,3}(-\d{1,3}(\.\d{1,3}){0,6})?$")


class SimulateConfig(BaseModel):
    """How a board answers under ``firmgrid node run --simulate``."""

    model_config = ConfigDict(extra="forbid")

    on_reset: str = Field(default="", max_length=4096, description="Printed after each reset.")
    replies: dict[str, str] = Field(
        default_factory=dict,
        description="When the received text ends with a key, print its value.",
    )


class PowerConfig(BaseModel):
    """A USB hub port whose power uhubctl can switch, for recovering a stuck board."""

    model_config = ConfigDict(extra="forbid")

    hub: str = Field(description="Hub location as uhubctl prints it, for example 1-1.")
    port: int = Field(ge=1, le=32)
    off_s: float = Field(default=2, ge=0.5, le=30, description="How long power stays off.")

    @field_validator("hub")
    @classmethod
    def _hub(cls, value: str) -> str:
        if not _HUB_LOCATION.match(value):
            raise ValueError("hub must be a uhubctl location such as 1-1 or 2-1.4")
        return value


class BoardConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(description="Short name, unique on this node, like s3-a.")
    family: str
    port: str = Field(description="Prefer a stable /dev/serial/by-id/... path.")
    reset: Literal["rts", "none"] = "rts"
    simulate: SimulateConfig | None = None
    power: PowerConfig | None = None

    @field_validator("id")
    @classmethod
    def _id(cls, value: str) -> str:
        if not _BOARD_ID.match(value):
            raise ValueError("board ids use lowercase letters, digits and '-' (max 63)")
        return value

    @field_validator("family")
    @classmethod
    def _family(cls, value: str) -> str:
        if value not in FAMILIES:
            get_family(value)
        return value


class SandboxConfig(BaseModel):
    """Run the flashing tool in a container. See docs/RUNNING-A-NODE.md."""

    model_config = ConfigDict(extra="forbid")

    runtime: Literal["podman", "docker"] = "podman"
    image: str = Field(
        default="localhost/firmgrid-flasher:0.1",
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._/:@-]{0,254}$",
        description="Image built from containers/flasher.Containerfile.",
    )


class NodeConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    coordinator: str = Field(description="Base URL of the coordinator.")
    token_file: Path | None = None
    work_dir: Path = Path("~/.local/share/firmgrid").expanduser()
    poll_interval_s: float = Field(default=5, ge=1, le=300)
    accept_projects: list[str] = Field(
        default_factory=lambda: ["*"],
        description="Project names this node runs jobs for. '*' accepts all approved projects.",
    )
    sandbox: SandboxConfig | None = Field(
        default=None, description="Flash inside a container. Recommended."
    )
    boards: list[BoardConfig] = Field(min_length=1, max_length=32)

    @field_validator("work_dir", "token_file")
    @classmethod
    def _expand(cls, value: Path | None) -> Path | None:
        return None if value is None else Path(value).expanduser()

    @field_validator("coordinator")
    @classmethod
    def _url(cls, value: str) -> str:
        value = value.rstrip("/")
        local = value.startswith(("http://localhost", "http://127.0.0.1"))
        if not value.startswith("https://") and not local:
            raise ValueError("the coordinator URL must use https:// (http only for localhost)")
        return value

    @model_validator(mode="after")
    def _unique(self) -> NodeConfig:
        ids = [b.id for b in self.boards]
        ports = [b.port for b in self.boards]
        if len(set(ids)) != len(ids):
            raise ValueError("board ids must be unique")
        if len(set(ports)) != len(ports):
            raise ValueError("two boards share one serial port")
        return self

    def token(self) -> str:
        env = os.environ.get("FIRMGRID_NODE_TOKEN")
        if env:
            return env.strip()
        if self.token_file is None:
            raise ValueError("set FIRMGRID_NODE_TOKEN or token_file in the node config")
        return Path(self.token_file).expanduser().read_text(encoding="utf-8").strip()


def load_node_config(path: str | Path) -> NodeConfig:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("the node config must be a YAML mapping")
    return NodeConfig.model_validate(data)

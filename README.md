<div align="center">

# FirmGrid

**Real-hardware testing for open source firmware, on boards that volunteers host at home.**

[![CI](https://github.com/Santhosh-zeta/firmgrid/actions/workflows/ci.yml/badge.svg)](https://github.com/Santhosh-zeta/firmgrid/actions/workflows/ci.yml)
[![CodeQL](https://github.com/Santhosh-zeta/firmgrid/actions/workflows/codeql.yml/badge.svg)](https://github.com/Santhosh-zeta/firmgrid/actions/workflows/codeql.yml)
[![License: Apache 2.0](https://img.shields.io/badge/license-Apache%202.0-1f6feb.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-3776ab.svg)](pyproject.toml)
[![Good first issues](https://img.shields.io/github/issues/Santhosh-zeta/firmgrid/good%20first%20issue?label=good%20first%20issues&color=7057ff)](https://github.com/Santhosh-zeta/firmgrid/labels/good%20first%20issue)
[![PRs welcome](https://img.shields.io/badge/PRs-welcome-2ea44f.svg)](CONTRIBUTING.md)

[Try it in two minutes](#try-it-in-two-minutes-no-hardware-needed) · [Job spec](docs/JOB-SPEC.md) · [Host a node](docs/RUNNING-A-NODE.md) · [Security model](docs/SECURITY-MODEL.md) · [Roadmap](docs/ROADMAP.md) · [Contributing](CONTRIBUTING.md)

</div>

---

## The problem

Open source firmware ships to real boards, but almost every project tests it only
in a compiler or an emulator. Building a hardware test lab takes money, space and
someone willing to maintain it, so most projects never get one. Meshtastic has
[asked for exactly this](https://github.com/meshtastic/firmware/issues/3774) since
May 2024, and the hardest part, one maintainer wrote, is finding someone able to
host a device lab at home.

## How FirmGrid works

FirmGrid pools many small labs into one network:

- **Volunteers** plug spare boards (ESP32 family today) into a Raspberry Pi and run
  the FirmGrid node agent.
- **Projects** add one step to their GitHub Actions workflow. Their firmware is
  flashed onto a matching board somewhere in the network, a serial test runs, and
  the result comes back to the pull request.
- **A coordinator** matches jobs to free boards and keeps projects and nodes apart.

```mermaid
flowchart LR
    subgraph P["Your project on GitHub"]
        B["Build firmware"] --> A["firmgrid action"]
    end
    subgraph C["Coordinator"]
        Q["Queue and match<br/>tokens, limits, results"]
    end
    subgraph N["Volunteer's Raspberry Pi"]
        NA["Node agent"] --> F["esptool<br/>in a sandbox"]
        NA --> S["Serial steps:<br/>reset, send, expect"]
        F --> BD["ESP32-S3"]
        S --> BD
    end
    A -- "spec + firmware" --> Q
    NA -- "polls for work" --> Q
    Q -- "lease + checksummed files" --> NA
    NA -- "pass / fail + log" --> Q
    Q -- "result" --> A
```

One job, from push to result:

```mermaid
sequenceDiagram
    autonumber
    participant GH as GitHub Actions
    participant CO as Coordinator
    participant ND as Node (Raspberry Pi)
    participant BD as Board
    GH->>CO: upload firmware, submit firmgrid.yaml
    ND->>CO: any work for an esp32-s3?
    CO-->>ND: lease job + artifact checksums
    ND->>CO: download artifacts, verify checksums
    ND->>BD: power-cycle, flash at validated offsets
    ND->>BD: reset, send "ping"
    BD-->>ND: "pong"
    ND->>CO: result: passed, serial log
    CO-->>GH: passed, the pull request check turns green
```

## Status

**v0.1, alpha.** The coordinator, node agent, job spec, CLI and GitHub Action work
and are tested, but the public network does not exist yet. You can run your own
coordinator and node today. See the [roadmap](docs/ROADMAP.md) for what comes next.

## Why it is safe to host a node

A node never runs code that a project sends it. A job can only choose which
checksummed firmware files go to which validated flash offsets, and a list of
serial steps: reset, send text, wait, and expect text (a plain substring, not a
regular expression). The firmware runs on the board, not on your Pi. Read the
full [security model](docs/SECURITY-MODEL.md), including what v0.1 does not yet
protect against.

## Try it in two minutes, no hardware needed

```bash
git clone https://github.com/Santhosh-zeta/firmgrid && cd firmgrid
python3 -m venv .venv && . .venv/bin/activate
python3 -m pip install -e ".[dev]"
./scripts/demo.sh
```

This starts a coordinator and a node with a simulated ESP32-S3, submits the
example job, and prints the result, the same way a GitHub Action would see it.

## Quick start

### Test your firmware (project)

1. Get a project token from a coordinator admin and save it as the repository
   secret `FIRMGRID_TOKEN`.
2. Add a job spec, `firmgrid.yaml`:

   ```yaml
   board: esp32-s3
   flash:
     - artifact: bootloader.bin
       offset: 0x0
     - artifact: partition-table.bin
       offset: 0x8000
     - artifact: app.bin
       offset: 0x10000
   steps:
     - reset: true
     - expect: "app_main started"
       timeout_s: 15
     - send: "ping\n"
     - expect: "pong"
   ```

3. Add the action after your build:

   ```yaml
   - uses: Santhosh-zeta/firmgrid@v0
     with:
       coordinator: https://firmgrid.example.org
       token: ${{ secrets.FIRMGRID_TOKEN }}
       spec: firmgrid.yaml
       artifacts: |
         bootloader.bin=build/bootloader/bootloader.bin
         partition-table.bin=build/partition_table/partition-table.bin
         app.bin=build/my-app.bin
   ```

A full workflow is in [examples/github-workflow.yml](examples/github-workflow.yml),
and every spec field is in [docs/JOB-SPEC.md](docs/JOB-SPEC.md).

### Host boards (volunteer)

```bash
python3 -m pip install "firmgrid[node]"
firmgrid node discover                       # find your boards' serial ports
cp examples/node.example.yaml node.yaml              # describe your boards
firmgrid node check --config node.yaml
FIRMGRID_NODE_TOKEN=fgn_... firmgrid node run --config node.yaml
```

[docs/RUNNING-A-NODE.md](docs/RUNNING-A-NODE.md) covers wiring, a systemd service
and what hosting costs you.

### Run a coordinator

```bash
python3 -m pip install "firmgrid[coordinator]"
firmgrid coordinator admin --db firmgrid.db add-project my-firmware   # prints a project token
firmgrid coordinator admin --db firmgrid.db add-node pi-1 --owner you # prints a node token
firmgrid coordinator serve --db firmgrid.db --artifacts artifacts --host 0.0.0.0 --port 8080
```

The coordinator serves a public status page at `/` (boards online, queue, recent
results; never tokens, logs or who hosted a job) and API docs at `/docs`.

Put it behind HTTPS (Caddy or a Cloudflare Tunnel both work). Nodes refuse plain
`http://` coordinators except on localhost.

## Supported boards

| Family | Flasher | Status |
|---|---|---|
| esp32, esp32-s2, esp32-s3, esp32-c3, esp32-c6 | esptool | v0.1 |
| RP2040 / RP2350, nRF52, STM32 | picotool, nrfutil, probe-rs | [roadmap](docs/ROADMAP.md) |

## How FirmGrid differs from what exists

| Tool | What it does | Gap FirmGrid fills |
|---|---|---|
| [labgrid](https://github.com/labgrid-project/labgrid), Linaro LAVA | Drive boards in a lab you own | No network across many small labs |
| [Jumpstarter](https://github.com/jumpstarter-dev/jumpstarter) | Lease hardware across teams in one Kubernetes setup | No public, volunteer-hosted pool |
| Per-project labs (Golioth, TinyUSB, Ferrous Systems) | Each project's private hardware CI | Closed to other projects |
| Mobile device farms (DeviceFarmer) | Android and iOS phones | No microcontrollers |

FirmGrid is meant to build on these, not replace them: labgrid and Jumpstarter
drivers are on the roadmap as node back ends.

## Development

```bash
python3 -m venv .venv && . .venv/bin/activate
python3 -m pip install -e ".[dev]"
pytest
ruff check . && ruff format --check .
```

The tests use a simulated board, so you need no hardware to contribute.

| Path | What it is |
|---|---|
| [`src/firmgrid/coordinator/`](src/firmgrid/coordinator) | HTTP API, job queue, tokens and the public status page |
| [`src/firmgrid/node/`](src/firmgrid/node) | Node agent: discovery, flashing, sandbox, power cycling, serial steps, simulator |
| [`src/firmgrid/spec.py`](src/firmgrid/spec.py) | The declarative job spec and its validation |
| [`src/firmgrid/cli.py`](src/firmgrid/cli.py) | The `firmgrid` command |
| [`action.yml`](action.yml) | The GitHub Action |
| [`docs/`](docs) | Architecture, job spec, node guide, security model, roadmap |

## Contributing

FirmGrid is young, and this is the best time to shape it. You can help without
any hardware:

- Pick a [starter task](docs/STARTER_TASKS.md) or an issue labelled
  [good first issue](https://github.com/Santhosh-zeta/firmgrid/labels/good%20first%20issue).
- Add a board family or a flasher (RP2040, nRF52 and STM32 are waiting).
- Host a node with a Raspberry Pi and a spare ESP32.
- Try to break the [security model](docs/SECURITY-MODEL.md) and tell us privately.

Read [CONTRIBUTING.md](CONTRIBUTING.md) first. Questions and ideas go to
[Discussions](https://github.com/Santhosh-zeta/firmgrid/discussions); see
[SUPPORT.md](SUPPORT.md) for where everything else goes.

### Contributors

<a href="https://github.com/Santhosh-zeta/firmgrid/graphs/contributors">
  <img src="https://contrib.rocks/image?repo=Santhosh-zeta/firmgrid" alt="Contributors to FirmGrid" />
</a>

### Star history

<a href="https://star-history.com/#Santhosh-zeta/firmgrid&Date">
  <img src="https://api.star-history.com/svg?repos=Santhosh-zeta/firmgrid&type=Date" alt="FirmGrid star history" width="600" />
</a>

## Citing FirmGrid

If you use FirmGrid in research or teaching, GitHub's "Cite this repository" button
gives you a ready citation from [CITATION.cff](CITATION.cff).

## License

[Apache 2.0](LICENSE). Copyright 2026 Santhosh V.

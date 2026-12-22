# FirmGrid

**Real-hardware testing for open source firmware, on boards that volunteers host at home.**

Open source firmware ships to real boards, but almost every project tests it only
in a compiler or an emulator. Building a hardware test lab takes money, space and
someone willing to maintain it, so most projects never get one. Meshtastic has
[asked for exactly this](https://github.com/meshtastic/firmware/issues/3774) since
May 2024, and the hardest part, one maintainer wrote, is finding someone able to
host a device lab at home.

FirmGrid pools many small labs into one network:

- **Volunteers** plug spare boards (ESP32 family today) into a Raspberry Pi and run
  the FirmGrid node agent.
- **Projects** add one step to their GitHub Actions workflow. Their firmware is
  flashed onto a matching board somewhere in the network, a serial test runs, and
  the result comes back to the pull request.
- **A coordinator** matches jobs to free boards and keeps projects and nodes apart.

```text
  GitHub Actions                 coordinator                    volunteer's Raspberry Pi
 ┌──────────────┐  upload +   ┌──────────────┐   lease job   ┌──────────────────────────┐
 │ build firmware├──submit───▶│ queue, match, │◀────poll──────┤ node agent               │
 │ firmgrid step │◀──result───┤ tokens, store │──artifacts───▶│  ├─ esptool → ESP32-S3   │
 └──────────────┘             └──────────────┘◀───result─────┤  └─ serial steps        │
                                                              └──────────────────────────┘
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

The tests use a simulated board, so you need no hardware to contribute. Start with
[CONTRIBUTING.md](CONTRIBUTING.md) and issues labelled `good first issue`.

## License

Apache-2.0. See [LICENSE](LICENSE).

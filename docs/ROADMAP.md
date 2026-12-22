# Roadmap

FirmGrid grows in small, usable steps. Each milestone ends with something a real
project can use.

## v0.1: one coordinator, one node, ESP32 (done)

- Job spec v1 with declarative serial steps
- Coordinator API with project and node tokens, artifacts, leases, retries
- Node agent with esptool flashing and a serial step engine
- `firmgrid` CLI and a GitHub Action
- Tests against a simulated board, CI, docs and a security model

## v0.2: first real users

Goal: ColdGuard runs its firmware tests on a real ESP32 through FirmGrid on every
merge to main.

- A simulated board mode for the node, so contributors can run the whole loop
  without hardware (done)
- USB power cycling between jobs with uhubctl (done)
- Run esptool in a container that sees only one USB device and has no network (done)
- Per-project limits on active jobs (done) and request rate limits
- Publish the package to PyPI and tag `v0` for the action
- Deploy a small public coordinator

## v0.3: more boards, more trust

- Flashers for RP2040/RP2350 (picotool), nRF52 (nrfutil) and STM32 (probe-rs)
- Signed jobs: projects sign specs and artifacts, nodes verify
- A radio policy per node, so volunteers can refuse jobs that need Wi-Fi or BLE
- Node reputation: track pass, fail and error rates per node so a flaky board is
  noticed and rested
- A status page showing boards online and queue length

## v0.4: network scale

- Postgres back end
- labgrid and Jumpstarter as node back ends, so existing labs can join
- Two-board jobs, for radio and mesh tests (for example two Meshtastic nodes
  talking to each other)
- An approval flow for pull requests from forks

## Later

- A public, live benchmark of how well AI coding agents write firmware that works
  on real boards, built on the network
- Measuring power draw during a test with an INA219 sensor on the node

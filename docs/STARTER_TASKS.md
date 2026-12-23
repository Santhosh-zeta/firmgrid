# Starter tasks

Small, well-scoped tasks for new contributors. Each takes an evening to a weekend, needs **no hardware** (the tests use a simulated board), and is written so it can be copied into a GitHub issue as it is.

Before you start, comment on the issue so two people do not build the same thing. If you get stuck, ask in the issue or in [Discussions](https://github.com/Santhosh-zeta/firmgrid/discussions); nobody expects a perfect first pull request.

---

## 1. Support ESP32-H2, ESP32-C5 and ESP32-P4

**Labels:** good first issue, boards

esptool can already flash these chips, but FirmGrid's board list stops at the ESP32-C6.

* Add `esp32-h2`, `esp32-c5` and `esp32-p4` to `FAMILIES` in `src/firmgrid/boards.py`, with the `--chip` value esptool expects and a sensible flash size limit.
* Update the board list in `docs/JOB-SPEC.md` and the "Supported boards" table in the README.
* Add a test in `tests/test_spec.py` that a job asking for each new family validates.

**Done when:** `pytest` passes and `firmgrid job validate` accepts a spec with `board: esp32-p4`.

## 2. `firmgrid node discover --json`

**Labels:** good first issue, node

`firmgrid node discover` prints a friendly list of USB serial devices. Scripts that set up a node would rather read JSON.

* Add a `--json` flag in `src/firmgrid/cli.py` that prints a list of objects with `path`, `description` and `hint`.
* Keep the current output as the default.
* Test it by faking `list_devices()` with `monkeypatch`.

**Done when:** the flag is tested, and `docs/RUNNING-A-NODE.md` mentions it.

## 3. Ship the systemd unit as a file

**Labels:** good first issue, node, docs

`docs/RUNNING-A-NODE.md` shows a systemd unit inside the text, so every volunteer copies it by hand.

* Move it to `examples/systemd/firmgrid-node.service`, and add hardening options that do not break serial access (`NoNewPrivileges=yes`, `ProtectSystem=strict`, `ProtectHome=yes`, `PrivateTmp=yes`).
* Point the docs at the file, with the two commands to install and start it.

**Done when:** the docs and the file agree, and a reviewer has run it on a Pi or explained why each option is safe.

## 4. Dark mode for the status page

**Labels:** good first issue, coordinator, accessibility

The public status page at `/` (`src/firmgrid/coordinator/dashboard.py`) is light only.

* Add a `@media (prefers-color-scheme: dark)` block that redefines the CSS variables. Replace the few colours written directly into rules (for example `#fbfbfa` and the pass and fail backgrounds) with variables first.
* Check the contrast of the pass, fail and error badges in both themes (WCAG AA).

**Done when:** `tests/test_dashboard.py` still passes and the pull request has a screenshot of each theme.

## 5. Test coverage in CI

**Labels:** good first issue, ci

* Add `pytest-cov` to the `dev` extra in `pyproject.toml`.
* Make the `test` job in `.github/workflows/ci.yml` print a coverage summary for Python 3.12 and add it to the job summary (`$GITHUB_STEP_SUMMARY`).
* Do not fail the build on a coverage number yet.

**Done when:** a CI run shows the coverage table on its summary page.

## 6. A PlatformIO example

**Labels:** good first issue, docs

Many hobby projects build with PlatformIO, not ESP-IDF. Its build output lives under `.pio/build/<env>/`.

* Add `examples/platformio-workflow.yml` that builds a PlatformIO project and runs it through the FirmGrid action, with the right artifact paths for `bootloader.bin`, `partitions.bin` and `firmware.bin` and their offsets.
* Add a matching job spec in `examples/jobs/`.

**Done when:** `firmgrid job validate` accepts the spec in CI, and the README links the example.

## 7. A container image for the coordinator

**Labels:** help wanted, coordinator

* Add a `Containerfile` that installs `firmgrid[coordinator]` and runs `firmgrid coordinator serve`, as a non-root user, with the database and artifacts on a volume.
* Add `examples/compose.yaml` that runs it behind Caddy with automatic HTTPS.
* Build the image in CI (no publishing yet).

**Done when:** `docker compose up` gives a working coordinator and a node can connect to it.

## 8. Host a node

**Labels:** help wanted, node-host

You have a Raspberry Pi and a spare ESP32? Follow [docs/RUNNING-A-NODE.md](RUNNING-A-NODE.md), run the simulated demo first, then the real node against your own coordinator, and tell us what was confusing with the "Host a node" issue form. Every report makes the guide better for the next volunteer.

# Contributing to FirmGrid

Thanks for helping. FirmGrid is built so you can contribute **without owning any
hardware**: the tests and the demo run against a simulated board.

New to open source? You are welcome here. Pick a [starter task](docs/STARTER_TASKS.md),
say hello on the issue, and ask anything in
[Discussions](https://github.com/Santhosh-zeta/firmgrid/discussions). Everyone taking
part follows the [code of conduct](CODE_OF_CONDUCT.md).

## Ways to help

- **Code:** issues labelled [`good first issue`](https://github.com/Santhosh-zeta/firmgrid/labels/good%20first%20issue)
  are small and well described; [`help wanted`](https://github.com/Santhosh-zeta/firmgrid/labels/help%20wanted)
  ones are bigger.
- **Boards:** add a board family or a flasher (`src/firmgrid/boards.py`,
  `src/firmgrid/node/flasher.py`).
- **Host a node:** a Raspberry Pi and a spare board make you part of the network.
  Open a "Host a node" issue.
- **Docs:** if something confused you, it will confuse the next person. Fixing it
  is a real contribution.
- **Security review:** read [docs/SECURITY-MODEL.md](docs/SECURITY-MODEL.md) and
  try to break it. Report what you find privately (see [SECURITY.md](SECURITY.md)).

## Set up

```bash
git clone https://github.com/<you>/firmgrid   # your fork
cd firmgrid
python3 -m venv .venv && . .venv/bin/activate
python3 -m pip install -e ".[dev]"
pytest
./scripts/demo.sh   # the full loop with a simulated board
```

To run a node by hand without hardware, use
`firmgrid node run --simulate --config examples/node.simulated.yaml`.

## Your first pull request, step by step

1. Comment on the issue you want to take, so it can be assigned to you.
2. Fork the repository and create a branch named for the change:
   `feat/esp32-p4`, `fix/discover-crash`, `docs/systemd`.
3. Make the change with tests. Run `pytest` and `ruff check . && ruff format --check .`.
4. Write commit messages that say what the change does, in the imperative:
   "Add ESP32-P4 board family", not "changes".
5. Open the pull request, fill in the template, and link the issue ("Closes #12").
6. A maintainer reviews within a few days. Review comments are about the code,
   never about you; it is normal to push a few rounds of changes.

## Before you open a pull request

- `pytest` passes and new behaviour has tests.
- `ruff check . && ruff format --check .` passes.
- Docs are updated if the job spec, CLI or API changed, and `CHANGELOG.md` has a
  line under "Unreleased".
- One topic per pull request.

## The one rule that never bends

**A job must never be able to run code on a node.** The job spec is declarative
on purpose. Pull requests that add a script, hook, shell command or regular
expression evaluated on the node will not be merged, however useful. If you need
something like that, open an issue first so we can find a safe design. See
[docs/SECURITY-MODEL.md](docs/SECURITY-MODEL.md).

## Code style

- Python 3.11+, type hints everywhere, small functions with clear names.
- Errors a volunteer or a project will read are full sentences that say what to do.
- No new runtime dependency without a reason in the pull request.

## Getting your work credited

Every merged contribution is listed in the release notes, and the README shows
everyone who has contributed.

Maintainers: the release steps are in [docs/RELEASING.md](docs/RELEASING.md).

By contributing you agree that your contribution is licensed under the MIT License.

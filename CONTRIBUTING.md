# Contributing to FirmGrid

Thanks for helping. FirmGrid is built so you can contribute without owning any
hardware: the tests run against a simulated board.

## Set up

```bash
git clone https://github.com/Santhosh-zeta/firmgrid
cd firmgrid
python3 -m venv .venv && . .venv/bin/activate
python3 -m pip install -e ".[dev]"
pytest
./scripts/demo.sh   # the full loop with a simulated board
```

To run a node by hand without hardware, use
`firmgrid node run --simulate --config examples/node.simulated.yaml`.

## Before you open a pull request

- `pytest` passes and new behaviour has tests.
- `ruff check . && ruff format --check .` passes.
- Docs are updated if the job spec, CLI or API changed.
- One topic per pull request, linked to its issue ("Closes #12").

## The one rule that never bends

**A job must never be able to run code on a node.** The job spec is declarative
on purpose. Pull requests that add a script, hook, shell command or regular
expression evaluated on the node will not be merged, however useful. If you need
something like that, open an issue first so we can find a safe design. See
[docs/SECURITY-MODEL.md](docs/SECURITY-MODEL.md).

## Where to start

- Issues labelled `good first issue` are small and well described.
- Adding a board family: see `src/firmgrid/boards.py` and `src/firmgrid/node/flasher.py`.
- Hosting a node is a contribution too: open a "host a node" issue.

## Code style

- Python 3.11+, type hints everywhere, small functions with clear names.
- Errors a volunteer or a project will read are full sentences that say what to do.

Maintainers: the release steps are in [docs/RELEASING.md](docs/RELEASING.md).

By contributing you agree that your contribution is licensed under Apache-2.0.

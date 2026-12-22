# Architecture

FirmGrid has three parts that talk over one small HTTPS API.

```text
project (GitHub Actions)  ──▶  coordinator  ◀──  node agent (Raspberry Pi)  ──USB──▶  boards
```

## Coordinator (`src/firmgrid/coordinator/`)

- `app.py`: FastAPI routes and token checks. It holds no logic of its own.
- `service.py`: the rules: storing artifacts, validating and queueing jobs,
  leasing a job to a node, accepting results, expiring leases.
- `db.py`: SQLite schema and every query. One file keeps a self-hosted
  coordinator simple; Postgres is on the roadmap and only touches this module.

### Job lifecycle

```text
queued ──lease──▶ leased ──result──▶ passed | failed | error
   ▲                 │
   └──lease expired──┘   (retried once, then error)
queued | leased ──cancel──▶ cancelled
```

A lease lasts the job's `timeout_s` plus 120 s for download and flashing. The
coordinator expires leases lazily, whenever a job is read or a node asks for
work, so it needs no background worker.

### Matching

When a node asks for work it says which of its boards are idle. The coordinator
gives it the **oldest** queued job whose board family matches an idle board, whose
project is approved, and which the node's `accept_projects` allows. One job per
request keeps the protocol simple; a node with several boards just asks again.

## Node agent (`src/firmgrid/node/`)

- `agent.py`: the loop: heartbeat every 30 s, lease, run, report, back off when
  the coordinator is unreachable, stop cleanly on `SIGTERM`.
- `runner.py`: one job from start to finish: validate the spec again, download and
  verify artifacts, flash, open the serial port, run the steps, clean up.
- `flasher.py`: builds the esptool command. New flashers implement the
  `Flasher` protocol.
- `serial_steps.py`: the step engine. It works against a `Transport` protocol, so
  tests use a simulated board and the real node uses `transport.py` (pyserial).
- `config.py`, `discovery.py`: the volunteer's config file and port discovery.

## Shared (`src/firmgrid/`)

- `spec.py`: the job spec, validated with pydantic, used by the CLI, the
  coordinator and the node. Validation runs in all three places.
- `protocol.py`: request and response bodies of the API.
- `results.py`: job and step results.
- `client.py`: HTTP clients for projects and nodes.
- `cli.py`: the `firmgrid` command.
- `action.yml` (repo root): the GitHub Action, a thin wrapper around
  `firmgrid job run`.

## API (v1)

| Method and path | Token | Purpose |
|---|---|---|
| `GET /healthz` | none | Liveness |
| `GET /v1/network` | none | Nodes online, boards per family, queue length |
| `POST /v1/artifacts` | project | Upload a firmware file, get its id and SHA-256 |
| `POST /v1/jobs` | project | Queue a job |
| `GET /v1/jobs/{id}` | project | Status and result |
| `POST /v1/jobs/{id}/cancel` | project | Cancel a queued or running job |
| `POST /v1/node/heartbeat` | node | Report boards and accepted projects |
| `POST /v1/node/lease` | node | Get a job for an idle board (204 if none) |
| `GET /v1/node/artifacts/{id}` | node | Download an artifact of the current lease |
| `POST /v1/node/jobs/{id}/result` | node | Report the result |

The coordinator serves interactive API docs at `/docs`.

# Security model

FirmGrid asks volunteers to run strangers' firmware on hardware in their homes.
That only works if hosting a node is safe by design, so this document says
exactly what is protected, how, and what is not protected yet.

## Who we protect, from whom

| Asset | Threat | Main defence |
|---|---|---|
| The volunteer's Raspberry Pi | A job tries to run code on the Pi | Jobs are declarative; no job content is ever executed on the Pi |
| The volunteer's home network | Firmware on the board uses Wi-Fi or BLE | Project approval, per-node project allowlist (v0.1); RF policy (roadmap) |
| A project's results | Another project or node reads or forges them | Per-project and per-node tokens; only the lease holder may report |
| A project's firmware | Someone downloads it | Artifacts are served only to the node holding a lease on a job that uses them |
| The coordinator | Abuse, floods, oversized uploads | Size limits, spec limits, token revocation, project suspension |

## Defences in v0.1

**No remote code execution on nodes.** The job spec (see `src/firmgrid/spec.py`)
allows only: board family, baud rate, timeouts, flash images (artifact name plus
offset), fail patterns, and serial steps (`reset`, `send`, `wait_s`, `expect`).
Unknown fields are rejected. There is no `run`, `script` or hook field, and adding
one would break this model.

**Fixed tool invocation.** Flashing runs `python -m esptool` with an argument list
built by the node (`src/firmgrid/node/flasher.py`). Nothing from a job reaches a
shell or names a command. Files are written as `image-0.bin`, `image-1.bin` in a
fresh temporary directory, never under a name the project chose, and the directory
is deleted after the job.

**Optional flashing sandbox.** With `sandbox:` in the node config, esptool runs
in a podman or docker container with `--network=none`, `--read-only`,
`--cap-drop=ALL`, `no-new-privileges`, process and memory limits, the job's files
mounted read-only, and exactly one `--device`: the board's resolved serial port.
Without it, esptool runs as the node user, so we recommend the sandbox.

**Validated flash layout.** Offsets must be 4 KiB aligned, unique, and inside the
family's flash size, and an artifact may be flashed once per job.

**No pattern-matching denial of service.** `expect` and `fail_on` are plain
substrings searched in the last 64 KiB of output, so a job cannot hand the node a
regular expression that takes exponential time.

**Integrity of artifacts.** The coordinator stores the SHA-256 and size of every
upload. The node checks both while downloading and refuses a mismatch.

**Least-privilege tokens.** Project tokens can upload and submit and read their own
jobs. Node tokens can heartbeat, lease, download the artifacts of their current
lease, and report the result of their own lease. Tokens are random 256-bit values;
the coordinator stores only their SHA-256. Tokens can be rotated or revoked, and a
suspended project's token stops working at once.

**Isolation between projects.** A project cannot see another project's jobs and
cannot reference another project's artifacts.

**Bounded everything.** Artifacts are limited to 16 MiB, jobs to 900 s and 200
steps, step text to 1 KiB, and stored logs to the last 256 KiB. Expired leases are
retried once and then marked as an error. Each project may have at most 20 queued
or running jobs at once (`--max-active-jobs`), so one project cannot fill the queue
for everyone.

**HTTPS only.** Nodes refuse a plain `http://` coordinator except on localhost.

**Board recovery.** With a `power` section, a board is power-cycled through
uhubctl before each job and after any infrastructure error, so a firmware that
hangs the USB port cannot block the next job. The uhubctl call is a fixed
argument list, and the hub location is validated against uhubctl's format.

**Volunteer control.** `accept_projects` in the node config lets a volunteer run
jobs only for projects they trust.

## Not yet protected (planned)

- **Radio.** A board's firmware can use Wi-Fi or BLE. v0.1 relies on project
  approval and the allowlist. Planned: per-node RF policy, so a volunteer can host
  boards in a shielded box or refuse projects that need radio
  ([roadmap](ROADMAP.md)).
- **Signed jobs.** Planned: projects sign specs and artifacts, and nodes verify the
  signature, so a compromised coordinator cannot push firmware.
- **Rate limits** on uploads and requests per token, and quotas per node.
- **Fork pull requests.** GitHub does not give secrets to workflows from forks, so
  hardware runs on fork PRs need a maintainer-approved flow, planned for later.

## Reporting a vulnerability

See [SECURITY.md](../SECURITY.md). Please report privately, not in a public issue.

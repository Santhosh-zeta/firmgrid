# Job spec reference (version 1)

A job spec is a YAML file that tells a FirmGrid node which board to use, what to
flash, and what to check on the serial console. Check a spec locally with:

```bash
firmgrid job validate firmgrid.yaml
```

## Top-level fields

| Field | Type | Default | Notes |
|---|---|---|---|
| `version` | int | `1` | Only `1` exists. |
| `board` | string | required | One of `esp32`, `esp32-s2`, `esp32-s3`, `esp32-c3`, `esp32-c6`. |
| `baud` | int | `115200` | Serial console speed, 1200 to 4,000,000. |
| `timeout_s` | number | `180` | Whole-job limit for the serial steps, at most 900. |
| `flash` | list | required | 1 to 8 images, see below. |
| `fail_on` | list of strings | ESP-IDF panic markers | Output that fails the job at once. Use `[]` to disable. |
| `steps` | list | required | 1 to 200 steps, see below. |

Unknown fields are an error, so a typo never silently does nothing.

## `flash`

```yaml
flash:
  - artifact: bootloader.bin
    offset: 0x0
  - artifact: app.bin
    offset: 0x10000
```

- `artifact` names a file you upload with the job (letters, digits, `.`, `_`, `-`).
- `offset` is in bytes; YAML accepts hex like `0x10000`. Offsets must be 4 KiB
  aligned, unique and inside the chip's flash.

For an ESP-IDF project, the offsets are in `build/flasher_args.json`.

## `steps`

Each step does exactly one thing.

| Step | Example | What happens |
|---|---|---|
| `reset` | `- reset: true` | Pulses the board's reset line (RTS). |
| `send` | `- send: "ping\n"` | Writes the text to the serial port. Use double quotes for `\n`. |
| `expect` | `- expect: "pong"` | Waits until the output contains the text. |
| `wait_s` | `- wait_s: 2` | Waits, still recording output and checking `fail_on`. |

Every step also takes:

- `timeout_s` (default 10, at most 300): how long an `expect` may wait.
- `name`: a label shown in results instead of the default description.

### How `expect` matches

- It is a **plain substring**, not a regular expression. This is deliberate: it
  keeps nodes safe from patterns that take exponential time to match.
- It only matches output that arrived **after the previous `send` or `reset`**.
  A "pong" printed at boot cannot satisfy an `expect: "pong"` that follows
  `send: "ping\n"`.
- Output is searched in a rolling 64 KiB window, so a very chatty board should
  `expect` soon after the output it wants.

## Results

| Status | Meaning |
|---|---|
| `passed` | Every step succeeded. |
| `failed` | The firmware ran and a step failed, or a `fail_on` text appeared. Your bug. |
| `error` | The node could not run the job: download, flashing or the serial port failed, or no node finished it in two attempts. Not your bug. |
| `cancelled` | You cancelled it. |

The GitHub Action exits with 0 for `passed`, 1 for `failed` and 2 for anything
else, so you can tell a firmware failure from an infrastructure problem.

## A full example

See [examples/jobs/hello-esp32-s3.yaml](../examples/jobs/hello-esp32-s3.yaml).

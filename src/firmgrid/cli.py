"""The ``firmgrid`` command."""

from __future__ import annotations

import argparse
import json
import logging
import os
import sqlite3
import sys
from pathlib import Path

from pydantic import ValidationError

from firmgrid import __version__

EXIT_FAILED = 1
EXIT_ERROR = 2
EXIT_USAGE = 64


def _out(text: str = "") -> None:
    sys.stdout.write(text + "\n")


def _err(text: str) -> None:
    sys.stderr.write(text + "\n")


# -- job ------------------------------------------------------------------------


def cmd_job_validate(args: argparse.Namespace) -> int:
    from firmgrid.spec import load_spec

    try:
        spec = load_spec(args.spec)
    except (ValidationError, ValueError, OSError) as exc:
        _err(f"{args.spec}: invalid\n{exc}")
        return EXIT_USAGE
    _out(f"{args.spec}: valid ({spec.board}, {len(spec.flash)} image(s), {len(spec.steps)} steps)")
    return 0


def _parse_artifacts(items: list[str]) -> dict[str, Path]:
    artifacts: dict[str, Path] = {}
    for item in items:
        name, sep, path = item.partition("=")
        if not sep or not name or not path:
            raise ValueError(f"--artifact takes NAME=PATH, got {item!r}")
        artifacts[name.strip()] = Path(path.strip())
    return artifacts


def cmd_job_run(args: argparse.Namespace) -> int:
    from firmgrid.client import ApiError, ProjectClient
    from firmgrid.protocol import SubmitJobRequest
    from firmgrid.results import JobStatus
    from firmgrid.spec import load_spec

    token = os.environ.get("FIRMGRID_TOKEN")
    if not token:
        _err("set FIRMGRID_TOKEN to your project token")
        return EXIT_USAGE
    try:
        spec = load_spec(args.spec)
        files = _parse_artifacts(args.artifact)
    except (ValidationError, ValueError, OSError) as exc:
        _err(str(exc))
        return EXIT_USAGE
    missing = [n for n in spec.artifact_names if n not in files]
    if missing:
        _err(f"no --artifact given for: {', '.join(missing)}")
        return EXIT_USAGE

    client = ProjectClient(args.coordinator, token)
    try:
        ids = {}
        for name in spec.artifact_names:
            uploaded = client.upload(files[name])
            ids[name] = uploaded.id
            _out(f"uploaded {name}: {uploaded.size} bytes, sha256 {uploaded.sha256[:12]}")
        job = client.submit(
            SubmitJobRequest(
                spec=spec.model_dump(mode="json"),
                artifacts=ids,
                repo=os.environ.get("GITHUB_REPOSITORY"),
                ref=os.environ.get("GITHUB_REF"),
                sha=os.environ.get("GITHUB_SHA"),
                run_url=_github_run_url(),
            )
        )
        _out(f"queued {job.id} (board family: {job.board})")
        _write_output("job-id", job.id)
        if args.no_wait:
            return 0
        job = client.wait(
            job.id,
            timeout_s=args.wait_timeout,
            on_change=lambda j: _out(
                f"status: {j.status}" + (f" on {j.node}/{j.board_id}" if j.node else "")
            ),
        )
    except ApiError as exc:
        _err(str(exc))
        return EXIT_ERROR
    finally:
        client.close()

    _write_output("status", job.status.value)
    _report(job)
    if job.status is JobStatus.PASSED:
        return 0
    if job.status is JobStatus.FAILED:
        return EXIT_FAILED
    if not job.status.finished:
        _err(f"gave up waiting after {args.wait_timeout}s; the job is still {job.status}")
    return EXIT_ERROR


def _github_run_url() -> str | None:
    server = os.environ.get("GITHUB_SERVER_URL")
    repo = os.environ.get("GITHUB_REPOSITORY")
    run = os.environ.get("GITHUB_RUN_ID")
    if server and repo and run:
        return f"{server}/{repo}/actions/runs/{run}"
    return None


def _write_output(name: str, value: str) -> None:
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(f"{name}={value}\n")


def _report(job) -> None:
    result = job.result
    if result is None:
        return
    _out(f"\nresult: {result.status} - {result.summary}")
    marks = {"passed": "ok  ", "failed": "FAIL", "skipped": "skip"}
    for step in result.steps:
        line = f"  {marks[step.status.value]} {step.index + 1:>3}. {step.description}"
        if step.detail:
            line += f"  ({step.detail})"
        _out(line)
    if result.log:
        _out("\n--- log ---")
        _out(result.log)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(f"### FirmGrid: {result.status}\n\n{result.summary}\n\n")
            if job.node:
                fh.write(f"Ran on node `{job.node}`, board `{job.board_id}` ({job.board}).\n\n")
            fh.write("| # | Step | Result |\n|---|---|---|\n")
            for step in result.steps:
                detail = f" ({step.detail})" if step.detail else ""
                fh.write(f"| {step.index + 1} | {step.description} | {step.status}{detail} |\n")


def cmd_job_status(args: argparse.Namespace) -> int:
    from firmgrid.client import ApiError, ProjectClient

    token = os.environ.get("FIRMGRID_TOKEN")
    if not token:
        _err("set FIRMGRID_TOKEN to your project token")
        return EXIT_USAGE
    client = ProjectClient(args.coordinator, token)
    try:
        job = client.get(args.job_id)
    except ApiError as exc:
        _err(str(exc))
        return EXIT_ERROR
    finally:
        client.close()
    _out(json.dumps(job.model_dump(mode="json"), indent=2))
    return 0


# -- coordinator ----------------------------------------------------------------


def cmd_serve(args: argparse.Namespace) -> int:  # pragma: no cover - starts a server
    import uvicorn

    from firmgrid.coordinator.app import create_app

    app = create_app(args.db, args.artifacts, max_active_jobs=args.max_active_jobs)
    uvicorn.run(app, host=args.host, port=args.port, proxy_headers=True)
    return 0


def cmd_admin(args: argparse.Namespace) -> int:
    from firmgrid.coordinator.db import Database

    db = Database(args.db)
    try:
        if args.admin_cmd == "add-project":
            _, token = db.create_project(args.name)
            _out(f"project {args.name} created. Its token is shown once:\n{token}")
        elif args.admin_cmd == "add-node":
            _, token = db.create_node(args.name, owner=args.owner)
            _out(f"node {args.name} registered. Its token is shown once:\n{token}")
        elif args.admin_cmd == "rotate":
            token = db.rotate_token(args.kind, args.name)
            _out(f"old tokens revoked. New {args.kind} token:\n{token}")
        elif args.admin_cmd == "revoke":
            count = db.revoke(args.kind, args.name)
            _out(f"revoked {count} token(s) for {args.kind} {args.name}")
        elif args.admin_cmd in ("approve", "suspend"):
            db.set_project_approved(args.name, args.admin_cmd == "approve")
            _out(f"project {args.name} {args.admin_cmd}d")
    except KeyError as exc:
        _err(str(exc.args[0]))
        return EXIT_USAGE
    except sqlite3.IntegrityError:
        _err(f"a {args.admin_cmd.removeprefix('add-')} named {args.name!r} already exists")
        return EXIT_USAGE
    return 0


# -- node -----------------------------------------------------------------------


def cmd_node_run(args: argparse.Namespace) -> int:  # pragma: no cover - needs hardware
    from firmgrid.node.agent import NodeAgent
    from firmgrid.node.config import load_node_config

    config = load_node_config(args.config)
    if args.simulate:
        from firmgrid.node.simulator import SimulatedFlasher, simulated_transport

        logging.getLogger("firmgrid.node").warning(
            "simulated mode: no board is flashed and no serial port is opened"
        )
        NodeAgent(
            config, flasher=SimulatedFlasher(), open_transport=simulated_transport
        ).run_forever()
    else:
        NodeAgent(config).run_forever()
    return 0


def cmd_node_check(args: argparse.Namespace) -> int:
    from firmgrid.node.config import load_node_config

    try:
        config = load_node_config(args.config)
    except (ValidationError, ValueError, OSError) as exc:
        _err(f"{args.config}: invalid\n{exc}")
        return EXIT_USAGE
    _out(f"{args.config}: valid, {len(config.boards)} board(s)")
    for board in config.boards:
        present = "present" if Path(board.port).exists() else "NOT FOUND"
        _out(f"  {board.id:<16} {board.family:<10} {board.port} ({present})")
    return 0


def cmd_node_discover(args: argparse.Namespace) -> int:  # pragma: no cover - needs hardware
    from firmgrid.node.discovery import list_devices

    devices = list_devices()
    if not devices:
        _out("no USB serial devices found")
        return 0
    for d in devices:
        _out(f"{d.stable_path or d.device}")
        _out(f"    {d.description}" + (f" - {d.hint}" if d.hint else ""))
    _out("\nAdd each board to your node config with its family, using the stable path.")
    return 0


# -- parser -----------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="firmgrid", description="Hardware-in-the-loop testing on volunteer-hosted boards."
    )
    parser.add_argument("--version", action="version", version=f"firmgrid {__version__}")
    parser.add_argument("-v", "--verbose", action="store_true")
    sub = parser.add_subparsers(dest="cmd", required=True)

    job = sub.add_parser("job", help="validate, submit and inspect test jobs").add_subparsers(
        dest="job_cmd", required=True
    )
    p = job.add_parser("validate", help="check a job spec file")
    p.add_argument("spec")
    p.set_defaults(func=cmd_job_validate)

    p = job.add_parser("run", help="upload firmware, queue a job and wait for its result")
    p.add_argument("spec")
    p.add_argument("--coordinator", default=os.environ.get("FIRMGRID_COORDINATOR"), required=False)
    p.add_argument("--artifact", action="append", default=[], metavar="NAME=PATH")
    p.add_argument("--wait-timeout", type=float, default=1800)
    p.add_argument("--no-wait", action="store_true")
    p.set_defaults(func=cmd_job_run)

    p = job.add_parser("status", help="show a job as JSON")
    p.add_argument("job_id")
    p.add_argument("--coordinator", default=os.environ.get("FIRMGRID_COORDINATOR"))
    p.set_defaults(func=cmd_job_status)

    coord = sub.add_parser("coordinator", help="run and administer a coordinator")
    csub = coord.add_subparsers(dest="coord_cmd", required=True)
    p = csub.add_parser("serve", help="start the HTTP API")
    p.add_argument("--db", default="firmgrid.db")
    p.add_argument("--artifacts", default="artifacts")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8080)
    p.add_argument(
        "--max-active-jobs",
        type=int,
        default=20,
        help="queued or running jobs allowed per project (default 20)",
    )
    p.set_defaults(func=cmd_serve)

    admin = csub.add_parser("admin", help="manage projects, nodes and tokens")
    admin.add_argument("--db", default="firmgrid.db")
    asub = admin.add_subparsers(dest="admin_cmd", required=True)
    p = asub.add_parser("add-project")
    p.add_argument("name")
    p = asub.add_parser("add-node")
    p.add_argument("name")
    p.add_argument("--owner")
    for verb in ("rotate", "revoke"):
        p = asub.add_parser(verb)
        p.add_argument("kind", choices=["project", "node"])
        p.add_argument("name")
    for verb in ("approve", "suspend"):
        p = asub.add_parser(verb, help=f"{verb} a project")
        p.add_argument("name")
    admin.set_defaults(func=cmd_admin)

    node = sub.add_parser("node", help="run a node next to your boards")
    nsub = node.add_subparsers(dest="node_cmd", required=True)
    p = nsub.add_parser("run", help="start the node agent")
    p.add_argument("--config", default="node.yaml")
    p.add_argument(
        "--simulate", action="store_true", help="answer from simulated boards; flash nothing"
    )
    p.set_defaults(func=cmd_node_run)
    p = nsub.add_parser("check", help="validate a node config and look for its ports")
    p.add_argument("--config", default="node.yaml")
    p.set_defaults(func=cmd_node_check)
    p = nsub.add_parser("discover", help="list USB serial devices")
    p.set_defaults(func=cmd_node_discover)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    if not args.verbose:
        logging.getLogger("httpx").setLevel(logging.WARNING)
    if getattr(args, "coordinator", "unset") is None:
        parser.error("--coordinator or FIRMGRID_COORDINATOR is required")
    return args.func(args)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())

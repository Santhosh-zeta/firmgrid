"""HTTP API of the coordinator (FastAPI).

No `from __future__ import annotations` here: FastAPI reads these annotations at
runtime to wire up authentication.
"""

from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, File, Header, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

from firmgrid import __version__
from firmgrid.coordinator.dashboard import render_dashboard
from firmgrid.coordinator.db import Database, Principal
from firmgrid.coordinator.service import DEFAULT_MAX_ACTIVE_JOBS, Coordinator, ServiceError
from firmgrid.protocol import (
    ArtifactView,
    HeartbeatRequest,
    JobView,
    LeaseRequest,
    LeaseResponse,
    SubmitJobRequest,
)
from firmgrid.results import JobResult


def create_app(
    db_path: str | Path,
    artifact_dir: str | Path,
    *,
    max_active_jobs: int = DEFAULT_MAX_ACTIVE_JOBS,
) -> FastAPI:
    coordinator = Coordinator(Database(db_path), artifact_dir, max_active_jobs=max_active_jobs)
    app = FastAPI(
        title="FirmGrid coordinator",
        version=__version__,
        description="Matches firmware test jobs with volunteer-hosted boards.",
    )
    app.state.coordinator = coordinator

    @app.exception_handler(ServiceError)
    async def _service_error(_: Request, exc: ServiceError) -> JSONResponse:
        return JSONResponse(status_code=exc.status, content={"detail": exc.message})

    def principal(authorization: Annotated[str | None, Header()] = None) -> Principal:
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(401, "missing bearer token")
        found = coordinator.db.principal(authorization.removeprefix("Bearer ").strip())
        if found is None:
            raise HTTPException(401, "unknown or revoked token")
        return found

    def project(who: Annotated[Principal, Depends(principal)]) -> Principal:
        if who.kind != "project":
            raise HTTPException(403, "this endpoint needs a project token")
        return who

    def node(who: Annotated[Principal, Depends(principal)]) -> Principal:
        if who.kind != "node":
            raise HTTPException(403, "this endpoint needs a node token")
        return who

    Project = Annotated[Principal, Depends(project)]
    Node = Annotated[Principal, Depends(node)]

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    def dashboard() -> HTMLResponse:
        return HTMLResponse(
            render_dashboard(coordinator),
            headers={
                "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'",
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
            },
        )

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    @app.get("/v1/network")
    def network() -> dict[str, object]:
        return coordinator.network_status()

    # -- project endpoints ----------------------------------------------------------

    @app.post("/v1/artifacts", status_code=201)
    def upload_artifact(who: Project, file: Annotated[UploadFile, File()]) -> ArtifactView:
        return coordinator.store_artifact(who, file.file)

    @app.post("/v1/jobs", status_code=201)
    def submit_job(who: Project, body: SubmitJobRequest) -> JobView:
        return coordinator.submit(who, body)

    @app.get("/v1/jobs/{job_id}")
    def get_job(who: Project, job_id: str) -> JobView:
        return coordinator.get_job(who, job_id)

    @app.post("/v1/jobs/{job_id}/cancel")
    def cancel_job(who: Project, job_id: str) -> JobView:
        return coordinator.cancel(who, job_id)

    # -- node endpoints -------------------------------------------------------------

    @app.post("/v1/node/heartbeat", status_code=204)
    def heartbeat(who: Node, body: HeartbeatRequest) -> Response:
        coordinator.heartbeat(who, body)
        return Response(status_code=204)

    @app.post("/v1/node/lease", response_model=LeaseResponse | None)
    def lease(who: Node, body: LeaseRequest) -> LeaseResponse | Response:
        leased = coordinator.lease(who, body.idle_board_ids)
        return leased if leased is not None else Response(status_code=204)

    @app.get("/v1/node/artifacts/{artifact_id}")
    def download(who: Node, artifact_id: str) -> FileResponse:
        path = coordinator.artifact_path_for_node(who, artifact_id)
        return FileResponse(path, media_type="application/octet-stream")

    @app.post("/v1/node/jobs/{job_id}/result", status_code=204)
    def result(who: Node, job_id: str, body: JobResult) -> Response:
        coordinator.report(who, job_id, body)
        return Response(status_code=204)

    return app

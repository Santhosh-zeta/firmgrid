import time

from firmgrid.coordinator import service
from tests.conftest import auth


def _upload(world, name: str, data: bytes, token: str | None = None) -> str:
    response = world.api.post(
        "/v1/artifacts",
        headers=auth(token or world.project_token),
        files={"file": (name, data, "application/octet-stream")},
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _submit(world, spec_dict, token: str | None = None) -> dict:
    ids = {
        "bootloader.bin": _upload(world, "bl", b"\x01" * 100, token),
        "app.bin": _upload(world, "app", b"\x02" * 300, token),
    }
    response = world.api.post(
        "/v1/jobs",
        headers=auth(token or world.project_token),
        json={"spec": spec_dict, "artifacts": ids, "repo": "Santhosh-zeta/ColdGuard"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _heartbeat(world, boards=None, accept=None):
    body = {
        "agent_version": "test",
        "boards": boards or [{"id": "s3-a", "family": "esp32-s3"}],
        "accept_projects": accept or ["*"],
    }
    response = world.api.post("/v1/node/heartbeat", headers=auth(world.node_token), json=body)
    assert response.status_code == 204, response.text


def _lease(world, boards=("s3-a",)):
    return world.api.post(
        "/v1/node/lease", headers=auth(world.node_token), json={"idle_board_ids": list(boards)}
    )


def test_full_job_lifecycle(world, spec_dict):
    job = _submit(world, spec_dict)
    assert job["status"] == "queued"
    _heartbeat(world)

    lease = _lease(world)
    assert lease.status_code == 200, lease.text
    lease = lease.json()
    assert lease["job_id"] == job["id"]
    assert lease["board_id"] == "s3-a"
    assert lease["project"] == "coldguard"
    assert {a["name"] for a in lease["artifacts"]} == {"bootloader.bin", "app.bin"}

    art = next(a for a in lease["artifacts"] if a["name"] == "app.bin")
    blob = world.api.get(f"/v1/node/artifacts/{art['id']}", headers=auth(world.node_token))
    assert blob.status_code == 200
    assert blob.content == b"\x02" * 300

    # A board that is busy is not offered a second job.
    _submit(world, spec_dict)
    assert _lease(world).status_code == 204

    report = world.api.post(
        f"/v1/node/jobs/{job['id']}/result",
        headers=auth(world.node_token),
        json={"status": "passed", "summary": "all good", "log": "pong\n"},
    )
    assert report.status_code == 204, report.text

    done = world.api.get(f"/v1/jobs/{job['id']}", headers=auth(world.project_token)).json()
    assert done["status"] == "passed"
    assert done["node"] == "pi-1"
    assert done["result"]["log"] == "pong\n"
    assert done["repo"] == "Santhosh-zeta/ColdGuard"

    # The download is closed once the lease is over.
    gone = world.api.get(f"/v1/node/artifacts/{art['id']}", headers=auth(world.node_token))
    assert gone.status_code == 404


def test_tokens_are_checked(world, spec_dict):
    assert world.api.post("/v1/jobs", json={}).status_code == 401
    assert world.api.post("/v1/jobs", headers=auth("fgp_nope"), json={}).status_code == 401
    # A node cannot submit, and a project cannot lease.
    assert world.api.post("/v1/jobs", headers=auth(world.node_token), json={}).status_code == 403
    response = world.api.post(
        "/v1/node/lease", headers=auth(world.project_token), json={"idle_board_ids": ["x"]}
    )
    assert response.status_code == 403


def test_projects_cannot_see_each_others_jobs(world, spec_dict):
    job = _submit(world, spec_dict)
    other = world.api.get(f"/v1/jobs/{job['id']}", headers=auth(world.other_project_token))
    assert other.status_code == 404


def test_projects_cannot_use_each_others_artifacts(world, spec_dict):
    theirs = _upload(world, "x", b"\x03" * 10, world.other_project_token)
    mine = _upload(world, "y", b"\x04" * 10)
    response = world.api.post(
        "/v1/jobs",
        headers=auth(world.project_token),
        json={"spec": spec_dict, "artifacts": {"bootloader.bin": mine, "app.bin": theirs}},
    )
    assert response.status_code == 422
    assert "not uploaded by this project" in response.text


def test_artifact_names_must_match_the_spec(world, spec_dict):
    mine = _upload(world, "y", b"\x04" * 10)
    response = world.api.post(
        "/v1/jobs",
        headers=auth(world.project_token),
        json={"spec": spec_dict, "artifacts": {"app.bin": mine, "extra.bin": mine}},
    )
    assert response.status_code == 422
    assert "missing artifacts: bootloader.bin" in response.text


def test_invalid_spec_is_rejected(world, spec_dict):
    spec_dict["board"] = "toaster"
    response = world.api.post(
        "/v1/jobs", headers=auth(world.project_token), json={"spec": spec_dict, "artifacts": {}}
    )
    assert response.status_code == 422


def test_node_only_gets_jobs_for_its_board_families(world, spec_dict):
    _submit(world, spec_dict)
    _heartbeat(world, boards=[{"id": "c3-a", "family": "esp32-c3"}])
    assert _lease(world, boards=("c3-a",)).status_code == 204


def test_node_only_gets_projects_it_accepts(world, spec_dict):
    _submit(world, spec_dict)
    _heartbeat(world, accept=["meshtastic"])
    assert _lease(world).status_code == 204
    _heartbeat(world, accept=["coldguard"])
    assert _lease(world).status_code == 200


def test_suspended_project_cannot_submit(world, spec_dict):
    world.db.set_project_approved("coldguard", False)
    response = world.api.post("/v1/jobs", headers=auth(world.project_token), json={})
    assert response.status_code == 401


def test_only_the_lease_holder_reports(world, spec_dict):
    job = _submit(world, spec_dict)
    _, stranger = world.db.create_node("pi-2")
    response = world.api.post(
        f"/v1/node/jobs/{job['id']}/result",
        headers=auth(stranger),
        json={"status": "passed"},
    )
    assert response.status_code == 409


def test_expired_lease_is_retried_then_errors(world, spec_dict, monkeypatch):
    job = _submit(world, spec_dict)
    _heartbeat(world)
    assert _lease(world).status_code == 200

    real = time.time
    offset = 0.0
    monkeypatch.setattr(service.time, "time", lambda: real() + offset)

    offset = 10_000.0  # first lease expires: back to the queue
    view = world.api.get(f"/v1/jobs/{job['id']}", headers=auth(world.project_token)).json()
    assert view["status"] == "queued"
    assert view["attempts"] == 1

    assert _lease(world).status_code == 200
    offset = 20_000.0  # second lease expires: give up
    view = world.api.get(f"/v1/jobs/{job['id']}", headers=auth(world.project_token)).json()
    assert view["status"] == "error"
    assert "2 attempts" in view["result"]["summary"]


def test_cancel(world, spec_dict):
    job = _submit(world, spec_dict)
    response = world.api.post(f"/v1/jobs/{job['id']}/cancel", headers=auth(world.project_token))
    assert response.json()["status"] == "cancelled"
    again = world.api.post(f"/v1/jobs/{job['id']}/cancel", headers=auth(world.project_token))
    assert again.status_code == 409


def test_empty_and_oversized_artifacts(world, monkeypatch):
    empty = world.api.post(
        "/v1/artifacts", headers=auth(world.project_token), files={"file": ("e", b"")}
    )
    assert empty.status_code == 400
    monkeypatch.setattr(service, "MAX_ARTIFACT_BYTES", 10)
    big = world.api.post(
        "/v1/artifacts", headers=auth(world.project_token), files={"file": ("b", b"x" * 11)}
    )
    assert big.status_code == 413


def test_rotate_revokes_old_token(world):
    new = world.db.rotate_token("node", "pi-1")
    assert world.db.principal(world.node_token) is None
    assert world.db.principal(new).name == "pi-1"


def test_network_status_is_public(world):
    _heartbeat(world, boards=[{"id": "a", "family": "esp32-s3"}, {"id": "b", "family": "esp32"}])
    status = world.api.get("/v1/network").json()
    assert status == {"nodes_online": 1, "boards": {"esp32-s3": 1, "esp32": 1}, "jobs_queued": 0}


def test_project_active_job_limit(tmp_path, spec_dict):
    from fastapi.testclient import TestClient

    from firmgrid.coordinator.app import create_app

    app = create_app(tmp_path / "fg.db", tmp_path / "a", max_active_jobs=2)
    api = TestClient(app)
    _, token = app.state.coordinator.db.create_project("busy")
    ids = {}
    for name in ("bootloader.bin", "app.bin"):
        ids[name] = api.post(
            "/v1/artifacts", headers=auth(token), files={"file": (name, b"\x01")}
        ).json()["id"]
    body = {"spec": spec_dict, "artifacts": ids}
    first = api.post("/v1/jobs", headers=auth(token), json=body).json()
    assert api.post("/v1/jobs", headers=auth(token), json=body).status_code == 201
    third = api.post("/v1/jobs", headers=auth(token), json=body)
    assert third.status_code == 429
    assert "limit is 2" in third.text
    # Finished jobs no longer count.
    api.post(f"/v1/jobs/{first['id']}/cancel", headers=auth(token))
    assert api.post("/v1/jobs", headers=auth(token), json=body).status_code == 201

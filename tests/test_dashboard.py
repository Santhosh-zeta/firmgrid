from tests.conftest import auth


def test_dashboard_empty(world):
    page = world.api.get("/")
    assert page.status_code == 200
    assert "FirmGrid" in page.text
    assert "No jobs have finished yet." in page.text
    assert "default-src 'none'" in page.headers["content-security-policy"]


def _finished_job(world, spec_dict, token: str) -> None:
    files = {"file": ("a", b"\x01" * 10)}
    ids = {}
    for name in ("bootloader.bin", "app.bin"):
        response = world.api.post("/v1/artifacts", headers=auth(token), files=files)
        ids[name] = response.json()["id"]
    job = world.api.post(
        "/v1/jobs", headers=auth(token), json={"spec": spec_dict, "artifacts": ids}
    ).json()
    world.api.post(
        "/v1/node/heartbeat",
        headers=auth(world.node_token),
        json={"agent_version": "t", "boards": [{"id": "s3-a", "family": "esp32-s3"}]},
    )
    world.api.post(
        "/v1/node/lease", headers=auth(world.node_token), json={"idle_board_ids": ["s3-a"]}
    )
    world.api.post(
        f"/v1/node/jobs/{job['id']}/result",
        headers=auth(world.node_token),
        json={"status": "failed", "summary": "x", "log": "SECRET-LOG-LINE"},
    )


def test_dashboard_lists_finished_jobs_without_secrets(world, spec_dict):
    _, token = world.db.create_project("<script>alert(1)</script>")
    _finished_job(world, spec_dict, token)
    page = world.api.get("/").text
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page
    assert "<script>" not in page
    assert "pill failed" in page
    assert "SECRET-LOG-LINE" not in page
    assert token not in page
    assert "pi-1" not in page  # volunteers stay anonymous
    assert "jobs in 24h, 0 passed, 1 failed" in page

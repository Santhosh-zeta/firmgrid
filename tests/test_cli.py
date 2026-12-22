from pathlib import Path

from firmgrid.cli import main

EXAMPLE = Path(__file__).parent.parent / "examples" / "jobs" / "hello-esp32-s3.yaml"


def test_validate_ok(capsys):
    assert main(["job", "validate", str(EXAMPLE)]) == 0
    assert "valid (esp32-s3" in capsys.readouterr().out


def test_validate_bad(tmp_path, capsys):
    bad = tmp_path / "bad.yaml"
    bad.write_text("board: esp32\nflash: []\nsteps: []\n")
    assert main(["job", "validate", str(bad)]) == 64
    assert "invalid" in capsys.readouterr().err


def test_admin_creates_tokens(tmp_path, capsys):
    db = str(tmp_path / "fg.db")
    assert main(["coordinator", "admin", "--db", db, "add-project", "coldguard"]) == 0
    assert "fgp_" in capsys.readouterr().out
    assert main(["coordinator", "admin", "--db", db, "add-project", "coldguard"]) == 64
    assert "already exists" in capsys.readouterr().err
    assert main(["coordinator", "admin", "--db", db, "add-node", "pi-1", "--owner", "sano"]) == 0
    assert "fgn_" in capsys.readouterr().out
    assert main(["coordinator", "admin", "--db", db, "revoke", "node", "pi-1"]) == 0
    assert main(["coordinator", "admin", "--db", db, "revoke", "node", "nope"]) == 64


def test_node_check(tmp_path, capsys):
    config = tmp_path / "node.yaml"
    config.write_text(
        "coordinator: https://grid.example.org\n"
        "boards:\n  - id: s3-a\n    family: esp32-s3\n    port: /dev/does-not-exist\n"
    )
    assert main(["node", "check", "--config", str(config)]) == 0
    assert "NOT FOUND" in capsys.readouterr().out

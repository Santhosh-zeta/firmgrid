"""The public status page at ``/``.

Rendered on the server with escaped values, no JavaScript and no external
assets, so it is fast on a phone and safe to expose. It never shows tokens,
artifacts, logs or which volunteer ran a job.
"""

from __future__ import annotations

import time
from html import escape

from firmgrid import __version__
from firmgrid.boards import FAMILIES
from firmgrid.coordinator.service import Coordinator

REPO_URL = "https://github.com/Santhosh-zeta/firmgrid"

_CSS = """
:root{--bg:#f7f7f5;--card:#fff;--ink:#16181d;--muted:#5d6470;--line:#e4e4df;
--pass:#13795b;--fail:#b42318;--err:#b54708;--q:#3b5bdb}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);
font:16px/1.5 ui-sans-serif,system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
main{max-width:960px;margin:0 auto;padding:32px 20px 48px}
header{display:flex;flex-wrap:wrap;align-items:baseline;justify-content:space-between;gap:8px}
h1{font-size:28px;letter-spacing:-.02em;margin:0}h1 span{color:var(--muted);font-weight:500}
.tag{color:var(--muted);margin:4px 0 28px}
h2{font-size:15px;text-transform:uppercase;letter-spacing:.06em;color:var(--muted);
margin:32px 0 12px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px 18px}
.card b{display:block;font-size:34px;line-height:1.1;font-variant-numeric:tabular-nums}
.card small{color:var(--muted)}
table{width:100%;border-collapse:collapse;background:var(--card);border:1px solid var(--line);
border-radius:12px;overflow:hidden}
th,td{text-align:left;padding:10px 14px;border-bottom:1px solid var(--line);font-size:15px}
th{font-size:13px;color:var(--muted);font-weight:600;background:#fbfbfa}
tr:last-child td{border-bottom:0}td.num{font-variant-numeric:tabular-nums}
.pill{display:inline-block;padding:1px 10px;border-radius:999px;font-size:13px;font-weight:600}
.passed{background:#e6f4ee;color:var(--pass)}.failed{background:#fdecea;color:var(--fail)}
.error{background:#fef3e2;color:var(--err)}.cancelled{background:#eef0f3;color:var(--muted)}
.empty{color:var(--muted);padding:18px;background:var(--card);border:1px dashed var(--line);
border-radius:12px}
footer{margin-top:40px;color:var(--muted);font-size:14px}a{color:var(--q)}
@media (max-width:560px){th:nth-child(4),td:nth-child(4){display:none}}
"""


def _ago(ts: float, now: float) -> str:
    seconds = max(0, int(now - ts))
    if seconds < 60:
        return f"{seconds}s ago"
    if seconds < 3600:
        return f"{seconds // 60}m ago"
    if seconds < 86400:
        return f"{seconds // 3600}h ago"
    return f"{seconds // 86400}d ago"


def _duration(seconds: float | None) -> str:
    if seconds is None:
        return "-"
    if seconds < 60:
        return f"{seconds:.0f}s"
    return f"{seconds // 60:.0f}m {seconds % 60:.0f}s"


def render_dashboard(coordinator: Coordinator, *, now: float | None = None) -> str:
    now = time.time() if now is None else now
    network = coordinator.network_status()
    boards: dict[str, int] = network["boards"]  # type: ignore[assignment]
    stats = coordinator.stats_24h()
    recent = coordinator.recent_jobs()
    passed, failed = stats.get("passed", 0), stats.get("failed", 0)
    finished = sum(stats.values())

    cards = [
        (network["nodes_online"], "nodes online"),
        (sum(boards.values()), "boards online"),
        (network["jobs_queued"], "jobs waiting"),
        (finished, f"jobs in 24h, {passed} passed, {failed} failed"),
    ]
    card_html = "".join(
        f'<div class="card"><b>{escape(str(value))}</b><small>{escape(label)}</small></div>'
        for value, label in cards
    )

    family_rows = "".join(
        f"<tr><td>{escape(name)}</td><td class='num'>{boards.get(name, 0)}</td></tr>"
        for name in sorted(FAMILIES)
    )

    if recent:
        rows = []
        for j in recent:
            status = escape(str(j["status"]))
            took = escape(_duration(j["duration_s"]))  # type: ignore[arg-type]
            when = escape(_ago(float(j["finished_at"]), now))  # type: ignore[arg-type]
            rows.append(
                f"<tr><td>{escape(str(j['project']))}</td><td>{escape(str(j['board']))}</td>"
                f"<td><span class='pill {status}'>{status}</span></td>"
                f"<td class='num'>{took}</td><td class='num'>{when}</td></tr>"
            )
        job_rows = "".join(rows)
        jobs_html = (
            "<table><thead><tr><th>Project</th><th>Board</th><th>Result</th>"
            f"<th>Took</th><th>Finished</th></tr></thead><tbody>{job_rows}</tbody></table>"
        )
    else:
        jobs_html = '<p class="empty">No jobs have finished yet.</p>'

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="refresh" content="30">
<title>FirmGrid network status</title>
<style>{_CSS}</style>
</head>
<body>
<main>
<header><h1>FirmGrid <span>network</span></h1><small>refreshes every 30s</small></header>
<p class="tag">Real boards, hosted by volunteers, testing open source firmware.</p>
<section class="cards">{card_html}</section>
<h2>Boards online</h2>
<table><thead><tr><th>Family</th><th>Boards</th></tr></thead><tbody>{family_rows}</tbody></table>
<h2>Recent jobs</h2>
{jobs_html}
<footer>FirmGrid {escape(__version__)} &middot;
<a href="{REPO_URL}">source</a> &middot;
<a href="{REPO_URL}/blob/main/docs/RUNNING-A-NODE.md">host a node</a> &middot;
<a href="/docs">API</a></footer>
</main>
</body>
</html>
"""

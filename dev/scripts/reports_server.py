#!/usr/bin/env python3
"""reports_server.py — small HTTP server with verdict-colored directory listings.

Quick interim version (drop-in replacement for `python -m http.server` at the
`reports/` root). Color-codes report folder links by verdict-class prefix
(happy/marginal/sad → green/yellow/red) and adds sort buttons for ordering
by the timestamp embedded between the prefix and `-report` in each folder
name.

Subtask 26 will replace this with a polished Flask app (inline PDF preview,
rendered markdown audit notes, systemd user-service for persistence). This
is the small interim version landed 2026-05-08 per Nate's tweak request.

Usage:
    nohup .venv/bin/python scripts/reports_server.py > /tmp/fishflow-reports-server.log 2>&1 &

Default port: 8765. Bind: 0.0.0.0 so Tailscale interface can reach it.
"""

from __future__ import annotations

import datetime
import http.server
import os
import re
import socketserver
import sys
from io import BytesIO
from pathlib import Path

PORT = 8765
ROOT = (Path(__file__).parent.parent / "reports").resolve()

# Folder-name pattern: <prefix>-<unix-ts>-report
NAME_RE = re.compile(r"^(?P<prefix>happy|marginal|sad)-(?P<ts>\d+)-report$")
# Older legacy format: just <unix-ts>-report (pre-prefix convention)
LEGACY_RE = re.compile(r"^(?P<ts>\d+)-report$")


INDEX_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>FishFlow reports</title>
<style>
  body {{
    font-family: 'Helvetica Neue', 'Helvetica', 'Arial', sans-serif;
    max-width: 900px; margin: 2em auto; padding: 0 1em; color: #222;
  }}
  h1 {{ font-size: 20pt; margin-bottom: 4pt; }}
  .blurb {{ color: #555; font-size: 10.5pt; }}
  .controls {{
    margin: 1.4em 0 1em 0; padding: 8pt 0;
    border-top: 1px solid #ddd; border-bottom: 1px solid #ddd;
  }}
  .controls button {{
    font-size: 10.5pt; padding: 4pt 12pt; margin-right: 6pt;
    background: #f4f4f4; border: 1px solid #bbb; border-radius: 3pt;
    cursor: pointer; font-family: inherit;
  }}
  .controls button:hover {{ background: #e8e8e8; }}
  .controls button.active {{ background: #d0d8e0; border-color: #888; }}
  .legend {{ font-size: 9.5pt; color: #555; margin-left: 1em; }}
  .legend-pip {{
    display: inline-block; width: 0.85em; height: 0.85em; border-radius: 50%;
    margin: 0 4pt 0 12pt; vertical-align: -1pt;
  }}
  ul {{ list-style: none; padding: 0; margin: 0; }}
  li {{
    padding: 6pt 0; border-bottom: 1px dotted #ddd;
    display: flex; align-items: baseline; gap: 14pt;
  }}
  li a {{
    text-decoration: none; font-family: 'Courier New', monospace;
    font-size: 11pt; font-weight: 600; flex: 1 1 auto;
  }}
  li a:hover {{ text-decoration: underline; }}
  .verdict-happy a    {{ color: #1f6e2c; }}
  .verdict-marginal a {{ color: #8a5a0a; }}
  .verdict-sad a      {{ color: #7a1818; }}
  .verdict-unknown a  {{ color: #555; }}
  .verdict-happy .legend-pip    {{ background: #1f6e2c; }}
  .verdict-marginal .legend-pip {{ background: #8a5a0a; }}
  .verdict-sad .legend-pip      {{ background: #7a1818; }}
  .ts-date {{
    font-size: 9.5pt; color: #888; font-family: 'Courier New', monospace;
    flex: 0 0 auto;
  }}
</style>
</head>
<body>
<h1>FishFlow reports</h1>
<p class="blurb">
  Click any report folder to view its <code>report.pdf</code> +
  <code>_audit_note.md</code>. Verdict is color-coded by folder-name
  prefix:
  <span class="legend">
    <span class="legend-pip" style="background:#1f6e2c"></span>FISH_FRIENDLY
    <span class="legend-pip" style="background:#8a5a0a"></span>MARGINAL
    <span class="legend-pip" style="background:#7a1818"></span>NOT_FISH_FRIENDLY
  </span>
</p>
<div class="controls">
  <button id="btn-newest" onclick="sortByTs(true, this)">Sort: newest first</button>
  <button id="btn-oldest" onclick="sortByTs(false, this)">Sort: oldest first</button>
  <button id="btn-alpha" onclick="sortByName(this)">Sort: alphabetical</button>
</div>
<ul id="reports">
{items}
</ul>
<script>
function clearActive() {{
  document.querySelectorAll('.controls button').forEach(b => b.classList.remove('active'));
}}
function sortByTs(desc, btn) {{
  const ul = document.getElementById('reports');
  const items = Array.from(ul.children);
  items.sort((a, b) => {{
    const ta = parseInt(a.dataset.ts || '0', 10);
    const tb = parseInt(b.dataset.ts || '0', 10);
    return desc ? (tb - ta) : (ta - tb);
  }});
  items.forEach(i => ul.appendChild(i));
  if (btn) {{ clearActive(); btn.classList.add('active'); }}
}}
function sortByName(btn) {{
  const ul = document.getElementById('reports');
  const items = Array.from(ul.children);
  items.sort((a, b) => a.dataset.name.localeCompare(b.dataset.name));
  items.forEach(i => ul.appendChild(i));
  if (btn) {{ clearActive(); btn.classList.add('active'); }}
}}
window.addEventListener('DOMContentLoaded', () => {{
  // Default: newest first on load.
  sortByTs(true, document.getElementById('btn-newest'));
}});
</script>
</body>
</html>
"""


def _ts_to_date(ts_str: str) -> str:
    try:
        ts = int(ts_str)
        dt = datetime.datetime.fromtimestamp(ts, tz=datetime.UTC)
        return dt.strftime("%Y-%m-%d %H:%M UTC")
    except (ValueError, OSError, OverflowError):
        return "—"


class ColorIndexHandler(http.server.SimpleHTTPRequestHandler):
    """SimpleHTTPRequestHandler with a custom root-directory index page."""

    def list_directory(self, path):
        # Only customize the root directory listing; subdirectories use default.
        if Path(path).resolve() != ROOT:
            return super().list_directory(path)

        try:
            entries = sorted(os.listdir(path))
        except OSError:
            self.send_error(404, "No permission to list directory")
            return None

        items_html: list[str] = []
        for entry in entries:
            full = Path(path) / entry
            if not full.is_dir():
                continue
            m = NAME_RE.match(entry)
            legacy_m = LEGACY_RE.match(entry) if not m else None
            if m:
                verdict_cls = f"verdict-{m.group('prefix')}"
                ts = m.group("ts")
            elif legacy_m:
                verdict_cls = "verdict-unknown"
                ts = legacy_m.group("ts")
            else:
                verdict_cls = "verdict-unknown"
                ts = "0"
            items_html.append(
                f'<li data-name="{entry}" data-ts="{ts}" class="{verdict_cls}">'
                f'<a href="{entry}/">{entry}</a>'
                f'<span class="ts-date">{_ts_to_date(ts)}</span></li>'
            )

        body = INDEX_HTML.format(items="\n".join(items_html))
        encoded = body.encode("utf-8", errors="surrogateescape")
        f = BytesIO(encoded)
        self.send_response(200)
        self.send_header("Content-type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        return f


class ReusableServer(socketserver.ThreadingTCPServer):
    # Set on the class so server_bind() picks it up BEFORE bind() is called.
    # Without this, restarting the server before TIME_WAIT expires fails with
    # "OSError: [Errno 98] Address already in use".
    allow_reuse_address = True


def main() -> int:
    if not ROOT.is_dir():
        print(f"reports root not found: {ROOT}", file=sys.stderr)
        return 1
    os.chdir(ROOT)
    with ReusableServer(("0.0.0.0", PORT), ColorIndexHandler) as httpd:
        print(f"Serving FishFlow reports at http://0.0.0.0:{PORT}/  (root: {ROOT})")
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\nshutting down")
    return 0


if __name__ == "__main__":
    sys.exit(main())

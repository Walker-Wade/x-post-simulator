"""Local review page. Standard-library HTTP only. Default path is mock.

A live adapter is refused unless the process was started with --yes and the
form also sends confirm=yes. Caps stay at $0.25 / $3. This module does not
call xAI by itself; the live branch uses the same CLI adapters.
"""

from __future__ import annotations

import html
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

from x_post_simulator import BANNER, DISCLAIMER
from x_post_simulator.cost import caps_from_env, read_ledger, spend_path
from x_post_simulator.errors import UserError
from x_post_simulator.adapters.mock import review as mock_review
from decimal import Decimal

PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>x-post-simulator</title>
<style>
  :root { color-scheme: light; }
  body { margin: 0; font: 16px/1.45 Georgia, "Iowan Old Style", serif; background: #f4f1ea; color: #1c1915; }
  main { max-width: 42rem; margin: 0 auto; padding: 1.25rem; }
  h1 { font-size: 1.6rem; line-height: 1.2; margin: 0 0 0.4rem; }
  .banner { background: #1c1915; color: #f4f1ea; padding: 0.7rem 0.9rem; border-radius: 6px; font-family: ui-sans-serif, system-ui, sans-serif; font-size: 0.95rem; }
  form, article { margin-top: 1rem; }
  textarea { width: 100%; min-height: 9rem; box-sizing: border-box; font: 1rem/1.4 ui-sans-serif, system-ui, sans-serif; padding: 0.6rem; }
  button { font: 1rem ui-sans-serif, system-ui, sans-serif; padding: 0.45rem 0.8rem; }
  label { display: block; margin: 0.6rem 0; font-family: ui-sans-serif, system-ui, sans-serif; font-size: 0.92rem; }
  pre { white-space: pre-wrap; font: 0.92rem/1.4 ui-sans-serif, system-ui, sans-serif; background: white; padding: 0.8rem; border-radius: 6px; }
  .warn { color: #6b2d2d; }
</style>
</head>
<body>
<main>
  <p class="banner">simulated review, not a traffic forecast</p>
  <h1>Review a draft before you post it</h1>
  <p>Three audience notes, three strategy rewrites, and a fact-check list for you. This page does not predict likes, reposts, or reach.</p>
  <form method="post" action="/review">
    <label for="draft">Draft</label>
    <textarea id="draft" name="draft" required placeholder="Paste the post you have not published."></textarea>
    <label><input type="checkbox" name="accept_data_terms" value="yes"> Include the synthetic same-circle count (still not a forecast)</label>
    <label><input type="checkbox" name="live" value="yes"> Ask for a live model call (needs the server started with --yes, then a key)</label>
    <label><input type="checkbox" name="confirm" value="yes"> I have read the outbound preview rule and want one live call</label>
    <button type="submit">Review</button>
  </form>
  __RESULT__
</main>
</body>
</html>
"""


def _page(result: str = "") -> bytes:
    body = PAGE.replace("__RESULT__", result)
    return body.encode("utf-8")


def render_result(payload: dict) -> str:
    from x_post_simulator.render import render_review

    return "<article><pre>" + html.escape(render_review(payload)) + "</pre></article>"


class Handler(BaseHTTPRequestHandler):
    server: ThreadingHTTPServer

    def log_message(self, fmt: str, *args) -> None:
        # Path only. Do not write the draft into the log.
        sys_stderr = __import__("sys").stderr
        sys_stderr.write("%s %s\n" % (self.address_string(), self.path.split("?", 1)[0]))

    def _send(self, status: int, body: bytes, content_type: str = "text/html; charset=utf-8") -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        if self.path.split("?", 1)[0] not in {"/", "/review"}:
            self._send(404, b"not found", "text/plain; charset=utf-8")
            return
        self._send(200, _page())

    def do_POST(self) -> None:  # noqa: N802
        if self.path.split("?", 1)[0] != "/review":
            self._send(404, b"not found", "text/plain; charset=utf-8")
            return
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length > 100_000:
            self._send(413, _page('<p class="warn">Draft is too large.</p>'))
            return
        raw = self.rfile.read(length).decode("utf-8", "replace")
        form = parse_qs(raw, keep_blank_values=True)
        draft = (form.get("draft") or [""])[0]
        accept = (form.get("accept_data_terms") or [""])[0] == "yes"
        live = (form.get("live") or [""])[0] == "yes"
        confirm = (form.get("confirm") or [""])[0] == "yes"
        allow_live = bool(getattr(self.server, "allow_live", False))
        if live or confirm:
            if not allow_live or not (live and confirm):
                message = (
                    "<p class='warn'>Live call refused. Start the server with "
                    "<code>serve --yes</code> and tick both live boxes. "
                    "Nothing was sent. " + html.escape(BANNER) + ".</p>"
                )
                self._send(403, _page(message))
                return
            message = (
                "<p class='warn'>This page will not place the live call itself. "
                "Run the CLI so the outbound preview is printed in your terminal:</p>"
                "<pre>"
                + html.escape(
                    "python3 -m x_post_simulator review --adapter grok_cli --yes --text "
                    + repr(draft[:500])
                )
                + "</pre><p>Or use <code>--adapter xai_api</code> with <code>XAI_API_KEY</code>. "
                "Caps stay $0.25 per probe and $3 cumulative. " + html.escape(DISCLAIMER) + "</p>"
            )
            self._send(200, _page(message))
            return
        try:
            caps = caps_from_env()
            ledger = read_ledger(spend_path(), strict=False)
            cumulative = Decimal("0") if ledger.unreadable else ledger.cumulative_usd
            payload = mock_review(draft, caps=caps, cumulative=cumulative, accept_data_terms=accept)
        except UserError as exc:
            self._send(400, _page(f"<p class='warn'>{html.escape(str(exc))}</p>"))
            return
        self._send(200, _page(render_result(payload)))


def serve(host: str, port: int, *, allow_live: bool = False) -> None:
    httpd = ThreadingHTTPServer((host, port), Handler)
    httpd.allow_live = allow_live  # type: ignore[attr-defined]
    __import__("sys").stderr.write(f"x-post-simulator UI at http://{host}:{port}/\n")
    httpd.serve_forever()

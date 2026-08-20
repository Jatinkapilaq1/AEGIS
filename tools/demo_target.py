#!/usr/bin/env python3
"""demo_target.py - deterministic, local-only demo target for the AEGIS golden path.

Serves a small intentionally-vulnerable site on 127.0.0.1:8123 (override with --port).
Every page is generated in-memory; nothing is written to disk and no outbound traffic
happens. It exists so the AEGIS golden journey (scan -> findings -> risk -> fix ->
verify -> report) can be demoed offline, safely and repeatably.

This is a purpose-built lab target. It must never be deployed or exposed outside
the loopback interface.
"""

import argparse
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BADGE = '<span style="color:#888;font-size:12px">AEGIS demo target</span>'
PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>{title}</title>
<style>
body{{font:15px/1.6 sans-serif;margin:40px auto;max-width:760px;padding:0 16px;color:#222}}
h1{{font-size:24px}} a{{color:#0b5cad}} input{{font:inherit;padding:6px}}
label{{display:inline-block;width:120px}} code{{background:#f2f2f2;padding:2px 5px}}
</style></head><body>{badge}<h1>{title}</h1>{body}</body></html>"""

INDEX_BODY = """
<p>Welcome to the AEGIS demo store. Browse, search, and log in to manage your
orders. This is a local lab target with intentionally planted weaknesses.</p>
<ul>
  <li><a href="/search?q=drill">Search the catalog</a></li>
  <li><a href="/login">Customer login</a></li>
  <li><a href="/redirect?url=/">Link out (redirect)</a></li>
  <li><a href="/admin">Admin console</a></li>
</ul>
<form method="get" action="/search">
  <label>Search</label><input name="q" placeholder="what are you looking for?" />
  <button type="submit">Go</button>
</form>
<p><small>Banner:</small><br>Server: DemoStore/1.2<br>Backend: SQLite 3.31</p>
"""

SEARCH_BODY = """
<p>Search results for: <b>{q}</b></p>
<ul>
  <li>Impact drill — $129.00</li>
  <li>Torque wrench — $74.50</li>
</ul>
<p>No results for the rest of your query. Try a different term.</p>
"""

LOGIN_BODY = """
<form method="post" action="/login">
  <p><label>Username</label><input name="username" /></p>
  <p><label>Password</label><input type="password" name="password" /></p>
  <p><button type="submit">Sign in</button></p>
</form>
<p style="color:#a33">Invalid username or password.</p>
<p>Forgot your password? <a href="/reset?user=admin">Reset it here</a>.</p>
"""

ADMIN_BODY = """
<p>Admin console — user management.</p>
<table>
  <tr><th>id</th><th>user</th><th>role</th></tr>
  <tr><td>1</td><td>admin</td><td>administrator</td></tr>
  <tr><td>2</td><td>staff</td><td>operator</td></tr>
</table>
<p><small>Only the administrator account may export customer data.</small></p>
"""


def html_page(title, body, extra=None):
    return PAGE.format(title=title, body=body, badge=BADGE) + (extra or "")


class Handler(BaseHTTPRequestHandler):
    server_version = "DemoStore/1.2"

    def _respond(self, code, body, ctype="text/html; charset=utf-8", extra=None):
        data = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path
        if path == "/robots.txt":
            self._respond(200, "User-agent: *\nDisallow: /admin\n", "text/plain")
            return
        if path.startswith("/search"):
            q = re.search(r"[?&]q=([^&]*)", path)
            value = (q.group(1) or "") if q else ""
            body = html_page("Search", SEARCH_BODY.format(q=value))
            self._respond(200, body)
            return
        if path.startswith("/redirect"):
            m = re.search(r"[?&]url=([^&]*)", path)
            target = m.group(1) or "/"
            self._respond(302, "", extra={"Location": target})
            return
        if path.startswith("/login") or path == "/login":
            self._respond(200, html_page("Sign in", LOGIN_BODY))
            return
        if path.startswith("/admin"):
            self._respond(200, html_page("Admin console", ADMIN_BODY))
            return
        if path == "/" or path == "":
            self._respond(200, html_page("AEGIS demo store", INDEX_BODY))
            return
        self._respond(404, html_page("Not found", "<p>Page not found.</p>"))

    def do_POST(self):
        if self.path == "/login":
            length = int(self.headers.get("Content-Length", 0))
            self.rfile.read(length)
            self._respond(200, html_page("Sign in",
                          LOGIN_BODY + '<p style="color:#a33">Invalid credentials.</p>'))
            return
        self._respond(404, html_page("Not found", "<p>Page not found.</p>"))

    def log_message(self, fmt, *args):
        sys.stderr.write("%s\n" % (fmt % args))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8123)
    args = parser.parse_args()
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print("AEGIS demo target listening on http://%s:%d/  (loopback only)" % (args.host, args.port))
    print("Scan this URL in AEGIS: http://%s:%d/  (or http://localhost:%d)" % (args.host, args.port, args.port))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Mock /api/internal/play/resolve for the local Nginx test.

Usage:
  FC_HOST=research-game-xxxx.cn-beijing.fcapp.run python3 mock_resolve.py
  # listens on 127.0.0.1:18099

Behavior:
  GET /resolve?sid=<32hex>  -> 200 + X-Fc-Host
  GET /resolve?sid=f...     -> 403 (used to verify nginx maps auth 403 -> 404)
  Anything else             -> 404

This file intentionally contains no credentials.
"""
import os
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

FC_HOST = os.environ["FC_HOST"]
PORT = int(os.environ.get("PORT", "18099"))


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        u = urlparse(self.path)
        if u.path not in ("/resolve", "/api/internal/play/resolve"):
            self.send_response(404)
            self.end_headers()
            return
        sid = parse_qs(u.query).get("sid", [""])[0]
        # A missing game must be 403, not 404: nginx auth_request maps only
        # 401/403 to the main request; 404 becomes a 500.
        if sid.startswith("f"):
            self.send_response(403)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("X-Fc-Host", FC_HOST)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, fmt, *args):
        print("[mock-resolve]", self.address_string(), fmt % args, flush=True)


if __name__ == "__main__":
    HTTPServer(("0.0.0.0", PORT), Handler).serve_forever()

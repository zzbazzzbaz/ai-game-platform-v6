from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from app.services.sandbox_proxy_service import SandboxProxyService

SHIM_PATH = Path(__file__).resolve().parents[1] / "app" / "assets" / "sandbox_shim.js"


def test_inject_html_shim_inserts_base_and_script() -> None:
    html = '<!doctype html><html><head><title>Game</title></head><body><script src="/dist/game.js"></script></body></html>'
    out = SandboxProxyService.inject_html_shim(html, "sbx-1234")
    assert '<base href="/sandbox/sbx-1234/" />' in out
    assert "data-sbx-shim" in out
    assert 'src="./dist/game.js"' in out


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_sandbox_shim_rewrites_same_origin_absolute_and_relative_urls() -> None:
    shim_code = SHIM_PATH.read_text(encoding="utf-8")
    harness = f"""
const origin = "https://ai-game-platform-v6.test.chatgqt.top";
const locationObj = {{
  origin,
  protocol: "https:",
  host: "ai-game-platform-v6.test.chatgqt.top",
  pathname: "/sandbox/sbx-test-123/",
  href: origin + "/sandbox/sbx-test-123/?dev=1",
}};
globalThis.location = locationObj;
globalThis.window = globalThis;

const recorded = {{ fetch: [], xhr: [], es: [], ws: [] }};
globalThis.fetch = (input) => {{
  recorded.fetch.push(typeof input === "string" ? input : input.url || String(input));
  return Promise.resolve({{ ok: true }});
}};
globalThis.XMLHttpRequest = function() {{}};
globalThis.XMLHttpRequest.prototype.open = function(method, url) {{
  recorded.xhr.push(String(url));
}};
globalThis.EventSource = class {{
  constructor(url) {{ recorded.es.push(String(url)); }}
}};
globalThis.WebSocket = class {{
  constructor(url) {{ recorded.ws.push(String(url)); }}
}};

{shim_code}

// 1. Socket.IO polling via XHR with same-origin absolute URL (the bug!)
const xhr = new XMLHttpRequest();
xhr.open("GET", origin + "/socket.io/?EIO=4&transport=polling&t=abc");
xhr.open("GET", "/api/rooms");
xhr.open("GET", origin + "/sandbox/sbx-test-123/api/rooms");
xhr.open("GET", "https://external.example.com/socket.io/");

// 2. fetch with relative, same-origin absolute, URL, Request, and cross-origin
window.fetch("/api/stats");
window.fetch(origin + "/socket.io/?EIO=4&transport=polling");
window.fetch(new URL("/api/leaderboard", origin));
window.fetch(new Request(origin + "/api/profile"));
window.fetch("https://cdn.example.com/asset.png");

// 3. EventSource
new window.EventSource("/__dev/reload");
new window.EventSource(origin + "/__dev/reload");

// 4. WebSocket (wss + same-origin)
new window.WebSocket("wss://ai-game-platform-v6.test.chatgqt.top/socket.io/?EIO=4&transport=websocket");
new window.WebSocket("wss://ai-game-platform-v6.test.chatgqt.top/sandbox/sbx-test-123/socket.io/?EIO=4&transport=websocket");
new window.WebSocket("wss://other.example.com/ws");

console.log(JSON.stringify(recorded));
"""
    proc = subprocess.run(
        ["node", "-e", harness],
        check=True,
        capture_output=True,
        text=True,
    )
    data = json.loads(proc.stdout)
    origin = "https://ai-game-platform-v6.test.chatgqt.top"
    prefix = "/sandbox/sbx-test-123"

    assert data["xhr"] == [
        f"{origin}{prefix}/socket.io/?EIO=4&transport=polling&t=abc",
        f"{origin}{prefix}/api/rooms",
        f"{origin}{prefix}/api/rooms",
        "https://external.example.com/socket.io/",
    ]
    assert data["fetch"] == [
        f"{origin}{prefix}/api/stats",
        f"{origin}{prefix}/socket.io/?EIO=4&transport=polling",
        f"{origin}{prefix}/api/leaderboard",
        f"{origin}{prefix}/api/profile",
        "https://cdn.example.com/asset.png",
    ]
    assert data["es"] == [
        f"{origin}{prefix}/__dev/reload",
        f"{origin}{prefix}/__dev/reload",
    ]
    assert data["ws"] == [
        f"wss://ai-game-platform-v6.test.chatgqt.top{prefix}/socket.io/?EIO=4&transport=websocket",
        f"wss://ai-game-platform-v6.test.chatgqt.top{prefix}/socket.io/?EIO=4&transport=websocket",
        "wss://other.example.com/ws",
    ]

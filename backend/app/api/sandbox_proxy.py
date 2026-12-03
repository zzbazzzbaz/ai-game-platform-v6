from __future__ import annotations

import re
from collections.abc import AsyncIterator

import httpx
from fastapi import APIRouter, HTTPException, Request
from starlette.responses import RedirectResponse, Response, StreamingResponse

from app.config import settings

router = APIRouter(tags=["沙盒同源预览代理"])

_SBX_RE = re.compile(r"^sbx-[a-zA-Z0-9-]+$")
_STRIP_RESP_HEADERS = frozenset(
    {
        "content-disposition",
        "content-security-policy",
        "content-encoding",
        "content-length",
        "transfer-encoding",
        "connection",
    }
)
_STRIP_REQ_HEADERS = frozenset({"host", "content-length", "accept-encoding", "connection"})

# 为旧模板快照动态注入路径重写垫片，兼容任意根路径请求
_SHIM_SCRIPT = """<script>
(() => {
  const m = location.pathname.match(/^(\\/sandbox\\/sbx-[^/]+)/);
  if (!m) return;
  const prefix = m[1];
  const fix = (u) => {
    if (typeof u !== "string") return u;
    if (u.startsWith("/") && !u.startsWith("//") && !u.startsWith(prefix + "/")) {
      return prefix + u;
    }
    return u;
  };
  const origFetch = window.fetch.bind(window);
  window.fetch = (input, init) => {
    if (typeof input === "string") return origFetch(fix(input), init);
    if (input instanceof URL && input.origin === location.origin) {
      return origFetch(fix(input.pathname) + input.search + input.hash, init);
    }
    return origFetch(input, init);
  };
  const origOpen = XMLHttpRequest.prototype.open;
  XMLHttpRequest.prototype.open = function (method, url, ...rest) {
    return origOpen.call(this, method, typeof url === "string" ? fix(url) : url, ...rest);
  };
  if (window.EventSource) {
    const OrigES = window.EventSource;
    window.EventSource = class extends OrigES {
      constructor(url, cfg) { super(typeof url === "string" ? fix(url) : url, cfg); }
    };
  }
  const OrigWS = window.WebSocket;
  window.WebSocket = class extends OrigWS {
    constructor(url, protocols) {
      let next = url;
      try {
        const parsed = new URL(String(url), location.href);
        if (parsed.origin === location.origin && !parsed.pathname.startsWith(prefix + "/")) {
          parsed.pathname = prefix + parsed.pathname;
          next = parsed.toString();
        }
      } catch {}
      if (protocols === undefined) super(next);
      else super(next, protocols);
    }
  };
})();
</script>"""


def _validate_sbx(sandbox_id: str) -> str:
    if not _SBX_RE.match(sandbox_id):
        raise HTTPException(status_code=400, detail="非法沙盒 ID")
    return f"https://{settings.sandbox_game_port}-{sandbox_id}.{settings.e2b_domain}"


@router.api_route("/sandbox/{sandbox_id}", methods=["GET", "HEAD"])
async def redirect_sandbox_slash(sandbox_id: str, request: Request) -> RedirectResponse:
    _validate_sbx(sandbox_id)
    qs = f"?{request.url.query}" if request.url.query else ""
    return RedirectResponse(url=f"/sandbox/{sandbox_id}/{qs}", status_code=307)


@router.api_route(
    "/sandbox/{sandbox_id}/{path:path}",
    methods=["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS", "HEAD"],
)
async def proxy_sandbox(sandbox_id: str, path: str, request: Request) -> Response:
    upstream_base = _validate_sbx(sandbox_id)
    target_url = f"{upstream_base}/{path}"
    if request.url.query:
        target_url = f"{target_url}?{request.url.query}"

    req_headers = {
        k: v for k, v in request.headers.items() if k.lower() not in _STRIP_REQ_HEADERS
    }
    req_headers["Accept-Encoding"] = "identity"
    body = await request.body()

    # SSE 长连接单独走流式转发
    if path == "__dev/reload" or "text/event-stream" in request.headers.get("accept", ""):
        client = httpx.AsyncClient(timeout=None)
        req = client.build_request(request.method, target_url, headers=req_headers, content=body)
        resp = await client.send(req, stream=True)

        async def _iter_sse() -> AsyncIterator[bytes]:
            try:
                async for chunk in resp.aiter_raw():
                    yield chunk
            finally:
                await resp.aclose()
                await client.aclose()

        out_headers = {
            k: v for k, v in resp.headers.items() if k.lower() not in _STRIP_RESP_HEADERS
        }
        out_headers["Cache-Control"] = "no-cache"
        out_headers["Content-Disposition"] = "inline"
        return StreamingResponse(_iter_sse(), status_code=resp.status_code, headers=out_headers)

    async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
        resp = await client.request(request.method, target_url, headers=req_headers, content=body)

    out_headers = {
        k: v for k, v in resp.headers.items() if k.lower() not in _STRIP_RESP_HEADERS
    }
    out_headers["Content-Disposition"] = "inline"

    content = resp.content
    ctype = resp.headers.get("content-type", "")
    if "text/html" in ctype and content:
        html = content.decode("utf-8", errors="replace")
        html = html.replace('src="/dist/game.js"', 'src="./dist/game.js"')
        if "data-sbx-shim" not in html and "<head>" in html:
            html = html.replace(
                "<head>",
                f'<head><base href="/sandbox/{sandbox_id}/" />{_SHIM_SCRIPT}',
                1,
            )
        content = html.encode("utf-8")

    return Response(content=content, status_code=resp.status_code, headers=out_headers)

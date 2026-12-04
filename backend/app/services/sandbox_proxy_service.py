from __future__ import annotations

import re
from collections.abc import AsyncIterator, Mapping
from pathlib import Path

import httpx
from starlette.responses import Response, StreamingResponse

from app.config import settings
from app.exceptions import BadRequestError

SANDBOX_ID_PATTERN = re.compile(r"^sbx-[a-zA-Z0-9-]+$")
SANDBOX_DEV_RELOAD_PATH = "__dev/reload"
SANDBOX_PROXY_TIMEOUT_SECONDS = 30.0
SANDBOX_PROXY_STRIP_REQ_HEADERS = frozenset(
    {"host", "content-length", "accept-encoding", "connection"}
)
SANDBOX_PROXY_STRIP_RESP_HEADERS = frozenset(
    {
        "content-disposition",
        "content-security-policy",
        "content-encoding",
        "content-length",
        "transfer-encoding",
        "connection",
    }
)
SANDBOX_PROXY_SHIM_MARKER = "data-sbx-shim"
_SHIM_JS = (
    Path(__file__).resolve().parents[1] / "assets" / "sandbox_shim.js"
).read_text(encoding="utf-8").strip()
# 为旧模板快照动态注入路径重写垫片，兼容任意根路径请求
SANDBOX_PROXY_SHIM_SCRIPT = f"<script {SANDBOX_PROXY_SHIM_MARKER}>\n{_SHIM_JS}\n</script>"


class SandboxProxyService:
    """沙盒同源预览反向代理服务：负责 ID 校验、SSE 透传与 HTML 路径重写垫片注入。"""

    def validate_sandbox_id(self, sandbox_id: str) -> None:
        if not SANDBOX_ID_PATTERN.match(sandbox_id):
            raise BadRequestError("非法沙盒 ID")

    def build_upstream_url(self, sandbox_id: str) -> str:
        self.validate_sandbox_id(sandbox_id)
        return f"https://{settings.sandbox_game_port}-{sandbox_id}.{settings.e2b_domain}"

    def build_slash_redirect_url(self, sandbox_id: str, query: str) -> str:
        self.validate_sandbox_id(sandbox_id)
        qs = f"?{query}" if query else ""
        return f"/sandbox/{sandbox_id}/{qs}"

    @staticmethod
    def filter_request_headers(headers: Mapping[str, str]) -> dict[str, str]:
        req_headers = {
            k: v for k, v in headers.items() if k.lower() not in SANDBOX_PROXY_STRIP_REQ_HEADERS
        }
        req_headers["Accept-Encoding"] = "identity"
        return req_headers

    @staticmethod
    def filter_response_headers(
        headers: Mapping[str, str], *, is_sse: bool = False
    ) -> dict[str, str]:
        out_headers = {
            k: v for k, v in headers.items() if k.lower() not in SANDBOX_PROXY_STRIP_RESP_HEADERS
        }
        if is_sse:
            out_headers["Cache-Control"] = "no-cache"
        out_headers["Content-Disposition"] = "inline"
        return out_headers

    @staticmethod
    def inject_html_shim(html: str, sandbox_id: str) -> str:
        html = html.replace('src="/dist/game.js"', 'src="./dist/game.js"')
        if SANDBOX_PROXY_SHIM_MARKER not in html and "<head>" in html:
            html = html.replace(
                "<head>",
                f'<head><base href="/sandbox/{sandbox_id}/" />{SANDBOX_PROXY_SHIM_SCRIPT}',
                1,
            )
        return html

    async def proxy_request(
        self,
        sandbox_id: str,
        path: str,
        *,
        method: str,
        query: str,
        headers: Mapping[str, str],
        body: bytes,
    ) -> Response:
        upstream_base = self.build_upstream_url(sandbox_id)
        target_url = f"{upstream_base}/{path}"
        if query:
            target_url = f"{target_url}?{query}"

        req_headers = self.filter_request_headers(headers)

        # SSE 长连接单独走流式转发
        if path == SANDBOX_DEV_RELOAD_PATH or "text/event-stream" in headers.get("accept", ""):
            client = httpx.AsyncClient(timeout=None)
            try:
                req = client.build_request(method, target_url, headers=req_headers, content=body)
                resp = await client.send(req, stream=True)
            except BaseException:
                await client.aclose()
                raise

            async def _iter_sse() -> AsyncIterator[bytes]:
                try:
                    async for chunk in resp.aiter_raw():
                        yield chunk
                finally:
                    await resp.aclose()
                    await client.aclose()

            out_headers = self.filter_response_headers(resp.headers, is_sse=True)
            return StreamingResponse(_iter_sse(), status_code=resp.status_code, headers=out_headers)

        async with httpx.AsyncClient(
            timeout=SANDBOX_PROXY_TIMEOUT_SECONDS, follow_redirects=True
        ) as client:
            resp = await client.request(method, target_url, headers=req_headers, content=body)

        out_headers = self.filter_response_headers(resp.headers)
        content = resp.content
        ctype = resp.headers.get("content-type", "")
        if "text/html" in ctype and content:
            html = content.decode("utf-8", errors="replace")
            content = self.inject_html_shim(html, sandbox_id).encode("utf-8")

        return Response(content=content, status_code=resp.status_code, headers=out_headers)

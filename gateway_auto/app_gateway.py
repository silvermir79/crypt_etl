from __future__ import annotations

import os
from typing import Dict, Iterable, List, Tuple

import anyio
import httpx
import websockets
from fastapi import FastAPI, Request, WebSocket
from starlette.responses import Response, StreamingResponse

"""Simple path-based reverse proxy (single URL)

- External:  http://127.0.0.1:<GATEWAY_PORT>
- UI (Streamlit) internal: http://127.0.0.1:<UI_PORT>
- API (FastAPI) internal:  http://127.0.0.1:<API_PORT>

Routing:
- /api/*  -> API (strip '/api')
- others  -> UI

This keeps a single user-facing URL while keeping UI/API as separate processes.
"""

BIND_HOST = os.getenv("CRYPTO_BIND_HOST", "127.0.0.1")
UI_PORT = int(os.getenv("CRYPTO_INNER_UI_PORT", "8511"))
API_PORT = int(os.getenv("CRYPTO_INNER_API_PORT", "8010"))

UI_BASE = f"http://{BIND_HOST}:{UI_PORT}"
API_BASE = f"http://{BIND_HOST}:{API_PORT}"

HOP_BY_HOP = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailers",
    "transfer-encoding",
    "upgrade",
}


def _split_api_path(path: str) -> tuple[bool, str]:
    # Returns (is_api, upstream_path)
    if path == "/api" or path.startswith("/api/"):
        up = path[len("/api"):]  # "" or "/..."
        return True, (up if up else "/")
    return False, path


def _filtered_headers(headers: Iterable[tuple[str, str]]) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for k, v in headers:
        lk = k.lower()
        if lk in HOP_BY_HOP:
            continue
        if lk == "host":
            continue
        # allow cookies/auth etc.
        out[k] = v
    return out


app = FastAPI(
    title="Crypto Event Radar Gateway",
    version="0.1.0",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)


@app.api_route("/{full_path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"])
async def proxy_http(request: Request, full_path: str):
    path = "/" + full_path
    is_api, upstream_path = _split_api_path(path)
    upstream_base = API_BASE if is_api else UI_BASE

    # Build upstream URL
    qs = request.url.query
    url = upstream_base + upstream_path + (f"?{qs}" if qs else "")

    method = request.method
    body = await request.body()
    headers = _filtered_headers(request.headers.items())

    # Help upstream apps understand external URL (important for Streamlit assets / redirects)
    host = request.headers.get("host")
    if host:
        headers["X-Forwarded-Host"] = host
        # best-effort port
        if ":" in host:
            headers["X-Forwarded-Port"] = host.split(":", 1)[1]
    headers["X-Forwarded-Proto"] = request.url.scheme

    timeout = httpx.Timeout(connect=10.0, read=600.0, write=60.0, pool=10.0)
    async with httpx.AsyncClient(follow_redirects=False, timeout=timeout) as client:
        async with client.stream(method, url, headers=headers, content=body if body else None) as resp:

            out_headers: Dict[str, str] = {}
            for k, v in resp.headers.items():
                lk = k.lower()
                if lk in HOP_BY_HOP:
                    continue
                if lk == "content-length":
                    continue
                out_headers[k] = v

            async def _aiter():
                async for chunk in resp.aiter_bytes():
                    yield chunk

            return StreamingResponse(_aiter(), status_code=resp.status_code, headers=out_headers)


@app.websocket("/{full_path:path}")
async def proxy_ws(websocket: WebSocket, full_path: str):
    path = "/" + full_path
    is_api, upstream_path = _split_api_path(path)

    # We only expect websocket traffic for UI (Streamlit). API websocket is not supported in MVP.
    if is_api:
        await websocket.close(code=1008)
        return

    query = websocket.url.query
    upstream_ws_url = f"ws://{BIND_HOST}:{UI_PORT}{upstream_path}" + (f"?{query}" if query else "")

    proto_hdr = websocket.headers.get("sec-websocket-protocol")
    subprotocols: List[str] | None = None
    if proto_hdr:
        subprotocols = [p.strip() for p in proto_hdr.split(",") if p.strip()]

    # Accept client websocket first
    await websocket.accept(subprotocol=subprotocols[0] if subprotocols else None)

    extra = []
    # Streamlit can reject Origin mismatch when proxying.
    # Use upstream origin (UI server) to avoid ws handshake failures.
    extra.append(("Origin", UI_BASE))
    if "cookie" in websocket.headers:
        extra.append(("Cookie", websocket.headers["cookie"]))

    async with websockets.connect(
        upstream_ws_url,
        extra_headers=extra,
        subprotocols=subprotocols,
        open_timeout=10,
        close_timeout=10,
        max_size=None,
    ) as upstream:

        async def client_to_upstream():
            while True:
                msg = await websocket.receive()
                t = msg.get("type")
                if t == "websocket.disconnect":
                    try:
                        await upstream.close()
                    except Exception:
                        pass
                    break
                if t == "websocket.receive":
                    if msg.get("text") is not None:
                        await upstream.send(msg["text"])
                    elif msg.get("bytes") is not None:
                        await upstream.send(msg["bytes"])

        async def upstream_to_client():
            try:
                while True:
                    data = await upstream.recv()
                    if isinstance(data, bytes):
                        await websocket.send_bytes(data)
                    else:
                        await websocket.send_text(data)
            except websockets.ConnectionClosed:
                try:
                    await websocket.close()
                except Exception:
                    pass

        await anyio.gather(client_to_upstream, upstream_to_client)

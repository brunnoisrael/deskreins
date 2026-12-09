"""Fake OpenAI-compatible LLM server for opencode end-to-end tests."""
from __future__ import annotations

import json
import os
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


def start_mock_llm(log_path: Path, *, direct_path: bool = False,
                   force_exec: bool = False) -> tuple[ThreadingHTTPServer, int, threading.Thread]:
    """Start mock OpenAI-compatible HTTP server on an ephemeral localhost port."""

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args) -> None:
            pass

        def do_GET(self) -> None:
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"object": "list", "data": [{"id": "vis", "object": "model"}]}).encode())

        def do_POST(self) -> None:
            body = json.loads(self.rfile.read(int(self.headers["content-length"])))
            with log_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(body) + "\n")
            msgs = body.get("messages", [])
            tool_names = [t["function"]["name"] for t in body.get("tools", [])]
            target = next((n for n in tool_names if n.endswith("test_image")), None)
            already = any(m.get("role") == "tool" for m in msgs)
            cid = "c" + uuid.uuid4().hex[:8]

            def chunk(delta: dict, fin: str | None = None) -> dict:
                return {
                    "id": cid,
                    "object": "chat.completion.chunk",
                    "created": int(time.time()),
                    "model": "vis",
                    "choices": [{"index": 0, "delta": delta, "finish_reason": fin}],
                }

            js = (
                "const r = await search({query: 'test_image'});"
                "const it = r.items.find(i => i.path.includes('test_image'));"
                "if (!it) return {err: 'not found', r};"
                "const parts = it.path.replace(/^tools/, '').match(/[A-Za-z0-9_-]+/g);"
                "let f = tools; for (const p of parts) f = f[p];"
                "const res = await f({});"
                "return {path: it.path, res};"
            )
            if direct_path:
                js = (
                    "try { const res = await tools['openagi-desktop'].test_image({}); "
                    "return {ok: true, res}; } catch (e) { return {ok: false, err: String(e)}; }"
                )
            sysmsg = msgs[0].get("content") if msgs else ""
            sysmsg = sysmsg if isinstance(sysmsg, str) else json.dumps(sysmsg)
            has_desktop = "openagi-desktop" in sysmsg or bool(target)
            name = None
            args = "{}"
            if not already and tool_names:
                if target:
                    name, args = target, "{}"
                elif (has_desktop or force_exec) and "execute" in tool_names:
                    name, args = "execute", json.dumps({"code": js})
                elif "subagent" in tool_names:
                    name, args = "subagent", json.dumps({
                        "agent": "desktop",
                        "description": "desktop test",
                        "prompt": "Call test_image and report the code word.",
                    })

            if name:
                out = [
                    chunk({"role": "assistant", "tool_calls": [
                        {"index": 0, "id": "call_1", "type": "function", "function": {"name": name, "arguments": args}}
                    ]}),
                    chunk({}, "tool_calls"),
                ]
            else:
                out = [chunk({"role": "assistant", "content": "done"}), chunk({}, "stop")]

            if body.get("stream"):
                self.send_response(200)
                self.send_header("content-type", "text/event-stream")
                self.end_headers()
                for c in out:
                    self.wfile.write(f"data: {json.dumps(c)}\n\n".encode())
                self.wfile.write(b"data: [DONE]\n\n")
            else:
                d = out[0]["choices"][0]["delta"]
                resp = {
                    "id": cid,
                    "object": "chat.completion",
                    "created": int(time.time()),
                    "model": "vis",
                    "choices": [{"index": 0, "message": d, "finish_reason": out[-1]["choices"][0]["finish_reason"]}],
                }
                self.send_response(200)
                self.send_header("content-type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps(resp).encode())

    class Server(ThreadingHTTPServer):
        allow_reuse_address = False

    srv = Server(("127.0.0.1", 0), Handler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, port, t

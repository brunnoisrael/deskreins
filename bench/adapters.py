"""Concrete ModelAdapter implementations for deskreins-bench (OpenAI-compatible & Claude CLI)."""
from __future__ import annotations

import json
import os
import subprocess
import urllib.request
from typing import Any

from .runner import AgentTurn


class OpenAICompatibleAdapter:
    """Drives any OpenAI-compatible Chat Completions endpoint with tool calling and vision."""

    def __init__(
        self,
        *,
        model: str = "gpt-4o",
        base_url: str | None = None,
        api_key: str | None = None,
        timeout_s: float = 60.0,
    ) -> None:
        self.model = model
        self.base_url = (base_url or os.environ.get("OPENAI_BASE_URL") or "https://api.openai.com/v1").rstrip("/")
        self.api_key = api_key or os.environ.get("OPENAI_API_KEY", "")
        self.timeout_s = timeout_s

    def next_turn(
        self,
        task_prompt: str,
        tools: list[dict[str, Any]],
        history: list[dict[str, Any]],
    ) -> AgentTurn:
        messages: list[dict[str, Any]] = [
            {
                "role": "system",
                "content": (
                    "You are operating a Windows desktop via MCP tools. "
                    "Complete the task accurately. Stop and reply DONE when finished."
                ),
            },
            {"role": "user", "content": task_prompt},
        ]
        for item in history:
            content_parts: list[dict[str, Any]] = []
            if item.get("text"):
                content_parts.append({"type": "text", "text": f"[{item['tool']}] {item['text']}"})
            for img in item.get("images", ()):
                mime = img.get("mimeType", "image/png")
                content_parts.append({
                    "type": "image_url",
                    "image_url": {"url": f"data:{mime};base64,{img['data']}"},
                })
            messages.append({
                "role": "user",
                "content": content_parts or f"[{item.get('tool')}] ok",
            })

        oai_tools = [
            {
                "type": "function",
                "function": {
                    "name": t["name"],
                    "description": t.get("description", ""),
                    "parameters": t.get("inputSchema", {"type": "object", "properties": {}}),
                },
            }
            for t in tools
        ]
        payload = json.dumps({
            "model": self.model,
            "messages": messages,
            "tools": oai_tools,
            "tool_choice": "auto",
        }).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=payload,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
        )
        with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
            body = json.loads(resp.read().decode("utf-8"))

        choice = body["choices"][0]["message"]
        usage = body.get("usage", {})
        calls: list[tuple[str, dict[str, Any]]] = []
        for tc in choice.get("tool_calls") or ():
            fn = tc.get("function", {})
            raw_args = fn.get("arguments") or "{}"
            calls.append((fn["name"], json.loads(raw_args) if isinstance(raw_args, str) else raw_args))

        return AgentTurn(
            tool_calls=calls,
            done=len(calls) == 0,
            tokens_in=int(usage.get("prompt_tokens", 0)),
            tokens_out=int(usage.get("completion_tokens", 0)),
        )


class ClaudeCliAdapter:
    """Drives `claude -p --output-format json` as a single-step JSON tool-call planner."""

    def __init__(self, *, model: str | None = None, timeout_s: float = 90.0) -> None:
        self.model = model
        self.timeout_s = timeout_s

    def next_turn(
        self,
        task_prompt: str,
        tools: list[dict[str, Any]],
        history: list[dict[str, Any]],
    ) -> AgentTurn:
        tool_names = [t["name"] for t in tools]
        hist_summary = [
            {"tool": h.get("tool"), "args": h.get("args"), "text": (h.get("text") or "")[:400]}
            for h in history[-8:]
        ]
        prompt = (
            f"Task: {task_prompt}\n"
            f"Available MCP tools: {tool_names}\n"
            f"Recent history: {json.dumps(hist_summary)}\n"
            'Respond ONLY with JSON: {"tool_calls": [{"name": "...", "args": {...}}], "done": false}'
        )
        cmd = ["claude", "-p", prompt, "--output-format", "json"]
        if self.model:
            cmd.extend(["--model", self.model])
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=self.timeout_s)
        if proc.returncode != 0:
            return AgentTurn(done=True)
        outer = json.loads(proc.stdout)
        text = outer.get("result", proc.stdout) if isinstance(outer, dict) else proc.stdout
        parsed = json.loads(text) if isinstance(text, str) else text
        calls = [(c["name"], c.get("args", {})) for c in parsed.get("tool_calls", [])]
        return AgentTurn(tool_calls=calls, done=bool(parsed.get("done", len(calls) == 0)))

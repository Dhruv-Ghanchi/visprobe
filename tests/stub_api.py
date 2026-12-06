"""A local HTTP server that speaks the Gemini generateContent and OpenAI/OpenRouter chat-completions JSON formats.

Tests point config.*_BASE_URL at it, so the real HTTP client, parsers, retry logic, cache and runner are exercised end to
end without network access or API keys. Behaviour can be scripted per request via StubAPI.script (a callable).
"""
from __future__ import annotations
import json, re, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ANSWER = "<answer>42</answer>"


def openai_reply(text, finish="stop", tokens=17):
    return {"id": "gen-stub", "object": "chat.completion", "model": "stub",
            "choices": [{"index": 0, "finish_reason": finish, "message": {"role": "assistant", "content": text}}],
            "usage": {"prompt_tokens": tokens - 5, "completion_tokens": 5, "total_tokens": tokens}}


def gemini_reply(text, tokens=19):
    return {"candidates": [{"content": {"role": "model", "parts": [{"text": text}]}, "finishReason": "STOP"}],
            "usageMetadata": {"promptTokenCount": tokens - 4, "candidatesTokenCount": 4, "totalTokenCount": tokens}}


MODELS = {"data": [
    {"id": "acme/vision-free:free", "name": "Acme Vision (free)", "architecture": {"input_modalities": ["text", "image"], "output_modalities": ["text"]},
     "pricing": {"prompt": "0", "completion": "0"}},
    {"id": "acme/vision-zero", "name": "Acme zero-priced", "architecture": {"input_modalities": ["image", "text"], "output_modalities": ["text"]},
     "pricing": {"prompt": "0", "completion": "0", "request": "0", "image": "0"}},
    {"id": "acme/text-only:free", "architecture": {"input_modalities": ["text"], "output_modalities": ["text"]}, "pricing": {}},
    {"id": "acme/vision-paid", "architecture": {"input_modalities": ["image", "text"], "output_modalities": ["text"]},
     "pricing": {"prompt": "0.000001", "completion": "0.000002"}},
    {"id": "acme/music:free", "architecture": {"input_modalities": ["text", "image"], "output_modalities": ["audio"]}, "pricing": {}},
    {"id": "openrouter/free", "architecture": {"input_modalities": ["text", "image"], "output_modalities": ["text"]}, "pricing": {}},
]}


class _Handler(BaseHTTPRequestHandler):
    stub: "StubAPI" = None

    def _send(self, status, body, headers=None):
        raw = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        for k, v in (headers or {}).items():
            self.send_header(k, str(v))
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        self.stub.log(self, None)
        if self.path.endswith("/models"):
            return self._send(200, MODELS)
        self._send(404, {"error": {"code": 404, "message": "not found"}})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        req = self.stub.log(self, body)
        out = self.stub.script(req) if self.stub.script else None
        if out is None:
            out = self.stub.default(req)
        status, payload, headers = (out + (None,))[:3] if len(out) == 2 else out
        self._send(status, payload, headers)

    def log_message(self, *a):
        pass


class StubAPI:
    def __init__(self):
        self.requests, self.script, self.lock = [], None, threading.Lock()
        handler = type("H", (_Handler,), {"stub": self})
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.url = f"http://127.0.0.1:{self.srv.server_port}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def log(self, h, body):
        req = dict(method=h.command, path=h.path, headers={k.lower(): v for k, v in h.headers.items()}, body=body)
        with self.lock:
            self.requests.append(req)
        return req

    def posts(self):
        return [r for r in self.requests if r["method"] == "POST"]

    @staticmethod
    def kind(req) -> str:
        """main / perception / reasoning, inferred from the prompt the client sent."""
        b = req["body"] or {}
        if "contents" in b:
            parts = b["contents"][0]["parts"]
            text = " ".join(p.get("text", "") for p in parts)
            has_img = any("inline_data" in p for p in parts)
        else:
            parts = [c for c in b["messages"][-1]["content"] if isinstance(c, dict)]
            text = " ".join(c.get("text", "") for c in parts)
            has_img = any(c.get("type") == "image_url" for c in parts)
        if not has_img:
            return "reasoning"            # stage 2 of the probe is text-only
        return "perception" if re.search(r"\bJSON\b", text) else "main"

    def default(self, req):
        if ":generateContent" in req["path"]:
            return 200, gemini_reply(ANSWER)
        if req["path"].endswith("/chat/completions"):
            return 200, openai_reply("{}" if self.kind(req) == "perception" else ANSWER)
        return 404, {"error": {"code": 404, "message": "unknown path"}}

    def reset(self):
        with self.lock:
            self.requests.clear()
        self.script = None

    def close(self):
        self.srv.shutdown()

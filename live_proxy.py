#!/usr/bin/env python3
"""Local OpenAI-compatible proxy to Mistral via the approved connector.

OpenClaw needs a model provider. An owner with their own key uses
`openclaw onboard --auth-choice mistral-api-key` directly and never
needs this file. This proxy exists for the live proof run on a machine
where the Mistral credential lives in Muse's connector vault: it
forwards chat completions through the registered custom.mistral
connector helper (surrogate swap, key never appears here), enforces a
hard request cap, and logs token usage per call so spend is measured,
not estimated from vibes.

  python3 live_proxy.py [--port 18799] [--max-requests 16]
                        [--model mistral-small-2603] [--log PATH]

Binds 127.0.0.1 only. Any bearer token is accepted locally; the real
credential is attached by the connector route to api.mistral.ai only.
"""
import argparse
import importlib.util
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HELPER = (Path.home() / "workspace/custom-connectors/custom.mistral"
          / "bin/mistral.py")
MAX_BODY_BYTES = 8 * 1024 * 1024  # generous for agent context, bounded


def load_helper():
    spec = importlib.util.spec_from_file_location("mistral_helper", HELPER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Proxy:
    def __init__(self, model, max_requests, log_path):
        self.helper = load_helper()
        self.model = model
        self.max_requests = max_requests
        self.log_path = Path(log_path) if log_path else None
        self.requests = 0
        self._lock = threading.Lock()
        self.prompt_tokens = 0
        self.completion_tokens = 0

    def log(self, entry):
        entry["ts"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        line = json.dumps(entry)
        print(line, flush=True)
        if self.log_path:
            with self.log_path.open("a") as f:
                f.write(line + "\n")

    def chat(self, body):
        # ThreadingHTTPServer serves each connection on its own
        # thread; the cap check and counter must be atomic or
        # parallel calls can all pass the check and overspend.
        with self._lock:
            if self.requests >= self.max_requests:
                return 429, {"error": {"message":
                             f"live proof cap reached: "
                             f"{self.max_requests} requests; "
                             "refusing more model spend",
                             "type": "cap_reached"}}
            self.requests += 1
            n = self.requests
        upstream = dict(body)
        upstream["model"] = self.model
        want_stream = bool(upstream.pop("stream", False))
        upstream.pop("stream_options", None)
        # Cap output so one turn cannot run away with the budget.
        cap = 3000
        for key in ("max_tokens", "max_completion_tokens"):
            if key in upstream:
                try:
                    upstream[key] = min(int(upstream[key]), cap)
                except (TypeError, ValueError):
                    upstream[key] = cap
        if "max_tokens" not in upstream and \
                "max_completion_tokens" not in upstream:
            upstream["max_tokens"] = cap
        started = time.monotonic()
        status, payload = self.helper.call(
            "POST", "/v1/chat/completions", upstream)
        usage = payload.get("usage", {}) if isinstance(payload, dict) else {}
        with self._lock:
            self.prompt_tokens += usage.get("prompt_tokens", 0) or 0
            self.completion_tokens += \
                usage.get("completion_tokens", 0) or 0
            totals = (self.prompt_tokens, self.completion_tokens)
        self.log({"n": n, "status": status,
                  "model": self.model,
                  "prompt_tokens": usage.get("prompt_tokens"),
                  "completion_tokens": usage.get("completion_tokens"),
                  "total_prompt_tokens": totals[0],
                  "total_completion_tokens": totals[1],
                  "seconds": round(time.monotonic() - started, 2),
                  "stream_requested": want_stream})
        return status, payload, want_stream


def sse_from_completion(payload):
    """Synthesize an OpenAI SSE stream from a complete response."""
    choice = (payload.get("choices") or [{}])[0]
    msg = choice.get("message", {})
    base = {"id": payload.get("id", "chatcmpl-live"),
            "object": "chat.completion.chunk",
            "created": payload.get("created", int(time.time())),
            "model": payload.get("model", "")}
    chunks = []
    delta = {"role": "assistant"}
    if msg.get("content"):
        delta["content"] = msg["content"]
    if msg.get("tool_calls"):
        delta["tool_calls"] = [
            dict(tc, index=i) for i, tc in enumerate(msg["tool_calls"])]
    chunks.append(dict(base, choices=[{"index": 0, "delta": delta,
                                       "finish_reason": None}]))
    chunks.append(dict(base, choices=[{
        "index": 0, "delta": {},
        "finish_reason": choice.get("finish_reason", "stop")}],
        usage=payload.get("usage")))
    out = "".join(f"data: {json.dumps(c)}\n\n" for c in chunks)
    return (out + "data: [DONE]\n\n").encode()


def make_handler(proxy):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, status, data, ctype="application/json"):
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _route(self):
            # Exact routes only, query string ignored: a suffix
            # match would let /anything/chat/completions spend
            # against the cap, and a query string would break
            # the real route.
            return self.path.split("?", 1)[0].rstrip("/") or "/"

        def do_GET(self):
            if self._route() in ("/models", "/v1/models"):
                data = json.dumps({"object": "list", "data": [{
                    "id": proxy.model, "object": "model",
                    "owned_by": "mistral-via-connector"}]}).encode()
                self._send(200, data)
            elif self._route() == "/health":
                self._send(200, json.dumps({
                    "ok": True, "requests": proxy.requests,
                    "max_requests": proxy.max_requests,
                    "prompt_tokens": proxy.prompt_tokens,
                    "completion_tokens": proxy.completion_tokens}).encode())
            else:
                self._send(404, b'{"error":{"message":"not found"}}')

        def do_POST(self):
            if self._route() not in ("/chat/completions",
                                      "/v1/chat/completions"):
                self._send(404, b'{"error":{"message":"not found"}}')
                return
            # Content-Length is attacker-shaped even on loopback:
            # missing, non-numeric, negative, or huge values must
            # refuse plainly, never hang reading or balloon memory.
            raw = self.headers.get("Content-Length")
            try:
                length = int(raw)
            except (TypeError, ValueError):
                length = -1
            if length <= 0 or length > MAX_BODY_BYTES:
                self._send(413, b'{"error":{"message":'
                           b'"content-length missing or too large"}}')
                return
            try:
                body = json.loads(self.rfile.read(length))
            except (json.JSONDecodeError, UnicodeDecodeError):
                self._send(400, b'{"error":{"message":"bad json"}}')
                return
            if not isinstance(body, dict):
                self._send(400, b'{"error":{"message":'
                           b'"body must be a JSON object"}}')
                return
            result = proxy.chat(body)
            if len(result) == 2:
                status, payload = result
                self._send(status, json.dumps(payload).encode())
                return
            status, payload, want_stream = result
            if want_stream and status < 300:
                self._send(200, sse_from_completion(payload),
                           "text/event-stream")
            else:
                self._send(status, json.dumps(payload).encode())

    return Handler


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--port", type=int, default=18799)
    ap.add_argument("--max-requests", type=int, default=16)
    ap.add_argument("--model", default="mistral-small-2603")
    ap.add_argument("--log", default=None)
    args = ap.parse_args(argv)
    proxy = Proxy(args.model, args.max_requests, args.log)
    server = ThreadingHTTPServer(("127.0.0.1", args.port),
                                 make_handler(proxy))
    print(f"live proxy on 127.0.0.1:{args.port} model={args.model} "
          f"max_requests={args.max_requests}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())

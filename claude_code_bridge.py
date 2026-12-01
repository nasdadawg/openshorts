#!/usr/bin/env python3
"""Host-side bridge: lets the Dockerized OpenShorts backend call the Claude
Code CLI for moment-picking, billed against the user's Claude subscription
instead of a metered API.

Why this has to live outside Docker: Claude Code's OAuth session lives in the
macOS Keychain ("Claude Code-credentials"), which a Linux container cannot
reach. This process runs on the host, where `claude` is already logged in,
and the container reaches it over the Docker bridge network.

Run on the HOST (not in Docker):
    python3 claude_code_bridge.py
Listens on 0.0.0.0:8787. The backend container reaches it at
http://host.docker.internal:8787 (Docker Desktop maps that DNS name to the
host regardless of which host interface this binds).
"""
import json
import re
import subprocess
from http.server import BaseHTTPRequestHandler, HTTPServer

PORT = 8787
TIMEOUT_S = 180


def _strip_fences(text: str) -> str:
    text = (text or "").strip()
    m = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, re.DOTALL)
    return m.group(1).strip() if m else text


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length", 0) or 0)
            body = json.loads(self.rfile.read(length) or b"{}")
            prompt = body.get("prompt", "")
            model = body.get("model") or "sonnet"
            if not prompt:
                return self._send(400, {"error": "prompt is required"})

            proc = subprocess.run(
                ["claude", "-p", prompt, "--output-format", "json",
                 "--model", model, "--restricted", "--no-session-persistence"],
                capture_output=True, text=True, timeout=TIMEOUT_S,
            )
            if proc.returncode != 0 and not proc.stdout.strip():
                return self._send(502, {"error": f"claude CLI exit {proc.returncode}: {proc.stderr[:500]}"})

            data = json.loads(proc.stdout)
            if data.get("is_error"):
                return self._send(502, {"error": data.get("result") or "claude CLI reported an error"})

            text = _strip_fences(data.get("result") or "")
            usage = data.get("usage") or {}
            resp = {
                "text": text,
                "usage": {
                    "prompt_tokens": int(usage.get("input_tokens", 0) or 0)
                                    + int(usage.get("cache_read_input_tokens", 0) or 0)
                                    + int(usage.get("cache_creation_input_tokens", 0) or 0),
                    "completion_tokens": int(usage.get("output_tokens", 0) or 0),
                },
                "total_cost_usd": data.get("total_cost_usd", 0),
            }
            self._send(200, resp)
        except subprocess.TimeoutExpired:
            self._send(504, {"error": f"claude CLI timed out after {TIMEOUT_S}s"})
        except Exception as e:  # noqa: BLE001
            self._send(500, {"error": f"{type(e).__name__}: {e}"})

    def _send(self, code, obj):
        payload = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, format, *args):  # noqa: A002 - matches base signature
        print("[claude-code-bridge]", format % args, flush=True)


if __name__ == "__main__":
    print(f"[claude-code-bridge] listening on 0.0.0.0:{PORT}", flush=True)
    HTTPServer(("0.0.0.0", PORT), Handler).serve_forever()

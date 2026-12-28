"""Exercise the real server, OpenAI client and PLE wire protocol on loopback."""

import base64
import json
import socket
import subprocess
import sys
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from websockets.sync.client import connect

HOST = "127.0.0.1"
MODEL = "gemini-3.8-flash"
APP = "http://127.0.0.1:8000/mcp/"
OUTPUT = "/app/out/pressure.csv"
REPORT = "pad,pressure_kPa\nB7,130\n"
ANSWER = f"Wrote {OUTPUT}. Pad B7 pressure is 130 kPa."
TASK = {
    "type": "task",
    "protocol": 1,
    "session": "synthetic",
    "workdir": "/app",
    "instruction": f"Look up pad B7 in the apps service. Save pad,pressure_kPa in {OUTPUT}.",
    "limits": {
        "agent_timeout_sec": 400,
        "exec_timeout_sec": 600,
        "max_output_bytes": 100000,
        "max_write_bytes": 10000000,
    },
    "mcp_servers": [{"name": "apps", "url": APP, "transport": "streamable-http"}],
}
CALLS = [
    ("pad_load", {"pad": "B7"}),
    (
        "quantity",
        {"expression": "F/A", "inputs": '{"F":[52,"kN"],"A":[0.4,"m^2"]}', "target": "kPa"},
    ),
    ("write_file", {"path": OUTPUT, "content": REPORT, "append": False}),
    ("check_files", {"paths": OUTPUT}),
]


class Model(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        turn = len(self.server.requests)
        self.server.requests.append((self.path, self.headers.get("Authorization"), body))
        message = {"role": "assistant", "content": ANSWER}
        if turn < len(CALLS):
            name, args = CALLS[turn]
            message.update(
                content=None,
                tool_calls=[
                    {
                        "type": "function",
                        "id": f"step{turn}",
                        "function": {"name": name, "arguments": json.dumps(args)},
                    }
                ],
            )
        data = json.dumps(
            {
                "object": "chat.completion",
                "created": 123,
                "model": MODEL,
                "id": f"test{turn}",
                "choices": [
                    {
                        "index": 0,
                        "message": message,
                        "finish_reason": "tool_calls" if turn < len(CALLS) else "stop",
                    }
                ],
                "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120},
            }
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class WireTest(unittest.TestCase):
    def setUp(self):
        model = ThreadingHTTPServer((HOST, 0), Model)
        self.addCleanup(model.server_close)
        self.requests = model.requests = []
        thread = threading.Thread(target=model.serve_forever, args=(0.05,), daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(model.shutdown)
        base = f"http://{HOST}:{model.server_port}/v1"
        with socket.socket() as sock:
            sock.bind((HOST, 0))
            port = sock.getsockname()[1]
        # No inherited keys, proxies or model configuration.
        env = {
            "RIVET_BIND_HOST": HOST,
            "PORT": str(port),
            "MODEL_NAME": MODEL,
            "MODEL_API": f"google-cloud/{MODEL}",
            "MODEL_API_KEY": "dummy",
            "OPENAI_API_KEY": "dummy",
            "MODEL_BASE_URL": base,
            "OPENAI_BASE_URL": base,
        }
        proc = subprocess.Popen(
            [sys.executable, "-B", "serve.py"],
            env=env,
            cwd=Path(__file__).resolve().parents[1],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        self.addCleanup(proc.communicate)
        self.addCleanup(proc.kill)
        deadline = time.monotonic() + 15
        while proc.poll() is None:
            try:
                self.ws = connect(
                    f"ws://{HOST}:{port}", proxy=None, open_timeout=2, close_timeout=1
                )
                break
            except ConnectionRefusedError:
                if time.monotonic() >= deadline:
                    self.fail("serve.py did not start")
                time.sleep(0.05)
        else:
            self.fail(proc.stderr.read().decode())
        self.addCleanup(self.ws.close)
        self.ws.send(json.dumps(TASK))

    def mcp(self, frame):
        self.assertEqual((frame["method"], frame["url"]), ("POST", APP))
        rpc = json.loads(base64.b64decode(frame["body_b64"]))
        method = rpc["method"]
        self.rpc.append(method)
        self.assertEqual(rpc["jsonrpc"], "2.0")
        if method != "initialize":
            self.assertEqual(frame["headers"]["Mcp-Session-Id"], "local-session")
            self.assertEqual(frame["headers"]["MCP-Protocol-Version"], "2025-03-26")
        if method == "notifications/initialized":
            self.assertNotIn("id", rpc)
            return {"status": 202, "headers": {}, "body_b64": ""}
        if method == "initialize":
            result = {"protocolVersion": "2025-03-26", "capabilities": {"tools": {}}}
        elif method == "tools/list":
            result = {
                "tools": [
                    {
                        "name": "pad_load",
                        "description": "Read force and area",
                        "inputSchema": {
                            "type": "object",
                            "required": ["pad"],
                            "properties": {"pad": {"type": "string"}},
                        },
                    }
                ]
            }
        else:
            self.assertEqual(method, "tools/call")
            self.assertEqual(rpc["params"], {"name": "pad_load", "arguments": {"pad": "B7"}})
            result = {"content": [{"type": "text", "text": "B7: 52 kN over 0.4 m²"}]}
        data = json.dumps({"jsonrpc": "2.0", "id": rpc["id"], "result": result})
        headers = {"Content-Type": "application/json", "mcp-session-id": "local-session"}
        if method == "tools/call":
            headers["Content-Type"] = "text/event-stream"
            data = f": keepalive\n\nevent: message\ndata: {data}\n\n"
        return {
            "status": 200,
            "headers": headers,
            "body_b64": base64.b64encode(data.encode()).decode(),
        }

    def test_project(self):
        self.rpc = []
        writes, usage = [], []
        for _ in range(32):
            frame = json.loads(self.ws.recv(timeout=5))
            kind = frame["type"]
            if kind == "usage":
                usage.append((frame["input_tokens"], frame["output_tokens"]))
                continue
            if kind == "log":
                continue
            if kind == "done":
                self.assertIn(ANSWER, frame["final_message"])
                break
            if kind == "http":
                reply = self.mcp(frame)
            elif kind == "write_file":
                data = base64.b64decode(frame["content_b64"])
                writes.append((frame["path"], frame["append"], data))
                reply = {"size": len(data)}
            elif kind == "exec":
                # No model-generated commands are ever run by this test.
                self.assertIn(OUTPUT, frame["command"])
                checks = [{"path": OUTPUT, "ok": True, "errors": [], "warnings": [], "rows": 2}]
                reply = {
                    "exit_code": 0,
                    "output": json.dumps(checks),
                    "timed_out": False,
                    "truncated": False,
                }
            else:
                self.fail(f"Unexpected frame {frame}")
            self.ws.send(json.dumps({"type": "result", "id": frame["id"], "ok": True, **reply}))
        else:
            self.fail("Missing done")
        self.assertEqual(
            self.rpc, ["initialize", "notifications/initialized", "tools/list", "tools/call"]
        )
        self.assertEqual(writes, [(OUTPUT, False, REPORT.encode())])
        self.assertEqual(usage, [(100, 20)] * (len(CALLS) + 1))
        self.assertEqual(len(self.requests), len(usage))
        expected = [
            "52 kN",
            "130 kilopascal",
            f"Wrote {len(REPORT)} bytes",
            '"rows": 2',
        ]
        for turn, (path, auth, body) in enumerate(self.requests):
            self.assertEqual(
                (path, auth, body["model"]), ("/v1/chat/completions", "Bearer dummy", MODEL)
            )
            if turn < len(CALLS):
                self.assertIn(CALLS[turn][0], [t["function"]["name"] for t in body["tools"]])
            if turn:
                tools = {
                    m["tool_call_id"]: m["content"] for m in body["messages"] if m["role"] == "tool"
                }
                self.assertIn(expected[turn - 1], tools[f"step{turn - 1}"])

    def test_cancel_pending_mcp_request(self):
        for _ in range(10):
            frame = json.loads(self.ws.recv(timeout=5))
            if frame["type"] in {"usage", "log"}:
                continue
            self.assertEqual(frame["type"], "http")
            self.ws.send(json.dumps({"type": "cancel", "reason": "timeout"}))
            final = json.loads(self.ws.recv(timeout=8))
            self.assertEqual(final["type"], "done")
            self.assertTrue(final["final_message"])
            self.assertEqual(len(self.requests), 0)
            return
        self.fail("No request to cancel")

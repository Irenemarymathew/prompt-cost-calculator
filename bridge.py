"""
HTTP Bridge Server — EAG v3 Assignment 4
==========================================
Same pattern as the Learning Roadmap bridge.
Sits between the Chrome extension and MCP server.

Run alongside prefab serve:
    python bridge.py
"""

import asyncio
import json
import sys
from pathlib import Path
from http.server import HTTPServer, BaseHTTPRequestHandler

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))

from server import estimate_tokens, save_calculation, push_prefab_dashboard

TOOLS = {
    "estimate_tokens":        lambda args: asyncio.run(estimate_tokens(**args)),
    "save_calculation":       lambda args: asyncio.run(save_calculation(**args)),
    "push_prefab_dashboard":  lambda args: asyncio.run(push_prefab_dashboard(**args)),
}


class BridgeHandler(BaseHTTPRequestHandler):

    def do_OPTIONS(self):
        self.send_response(200)
        self._cors()
        self.end_headers()

    def do_POST(self):
        if self.path != "/tool":
            self.send_response(404); self.end_headers(); return

        length = int(self.headers.get("Content-Length", 0))
        body   = json.loads(self.rfile.read(length))
        tool   = body.get("tool", "")
        args   = body.get("args", {})

        print(f"[Bridge] {tool}({json.dumps(args)[:80]})", flush=True)

        if tool not in TOOLS:
            result = {"error": f"Unknown tool: {tool}"}
        else:
            try:
                result = TOOLS[tool](args)
                if isinstance(result, str):
                    try:    result = json.loads(result)
                    except: result = {"raw": result}
            except Exception as e:
                result = {"error": str(e)}

        self.send_response(200)
        self._cors()
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(result).encode())

    def _cors(self):
        self.send_header("Access-Control-Allow-Origin",  "*")
        self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def log_message(self, *args): pass


def run_bridge(port=8765):
    server = HTTPServer(("127.0.0.1", port), BridgeHandler)
    print(f"[Bridge] Running on http://127.0.0.1:{port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    run_bridge()

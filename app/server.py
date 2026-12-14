"""
Stdlib HTTP server exposing POST /api/solve.

Local-only. No chat API, no external keys. Telemetry is recorded via atel
when the request is processed.
"""

from __future__ import annotations

import json
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

# Allow running from repo root
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lib.solver import EquationSolver, solve_equation  # noqa: E402
from atel.core import actions, init_db  # noqa: E402


class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, payload: dict) -> None:
        body = json.dumps(payload, default=str).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:
        if self.path != "/api/solve":
            return self._send(404, {"error": "not found"})

        length = int(self.headers.get("Content-Length", 0))
        try:
            data = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            return self._send(400, {"error": "invalid json"})

        eq = data.get("equation", "")
        if not eq:
            return self._send(400, {"error": "missing equation"})

        variable = data.get("variable")

        init_db()
        with actions("solve_equation", {"equation": eq, "variable": variable}) as ctx:
            result = solve_equation(eq, variable=variable)
            ctx["verified"] = result.get("verified")
            ctx["accepted_roots"] = result.get("accepted_roots")
            ctx["error"] = result.get("error")

        return self._send(200, result)

    def log_message(self, format: str, *args) -> None:
        # quieter default logging
        sys.stderr.write("%s - %s\n" % (self.address_string(), format % args))


def main(host: str = "localhost", port: int = 8000) -> None:
    server = HTTPServer((host, port), Handler)
    print(f"Serving POST /api/solve on http://{host}:{port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()

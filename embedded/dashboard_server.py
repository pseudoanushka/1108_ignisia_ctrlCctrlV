"""Local dashboard for verified QNX synthetic replay. No third-party dependencies."""
import argparse
import json
import os
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from embedded.run_vm import run, check

ROOT = Path(__file__).resolve().parents[1]
LOCK = threading.Lock()
STATE = {"status": "idle", "message": "Ready to boot QNX."}
STATIC = {"/": "qnx_monitor.html", "/qnx_monitor.html": "qnx_monitor.html",
          "/qnx_monitor.css": "qnx_monitor.css", "/qnx_monitor.js": "qnx_monitor.js",
          "/screen1.html": "screen1.html", "/screen2.html": "screen2.html",
          "/screen3.html": "screen3.html", "/login.html": "login.html",
          "/family_dashboard.html": "family_dashboard.html"}


def evaluate():
    try:
        local = ROOT/".local_data"
        log = run(local/"qemu-local/qemu-system-x86_64.exe", local/"qnx8-vm/monitor.ifs")
        summary = check(log, (local/"monitor_expected.txt").read_text())
        output = log.split("BEGIN_REPLAY\n")[1].split("END_REPLAY\n")[0].splitlines()
        inputs = (local/"monitor_synthetic.txt").read_text().splitlines()
        beds = []
        for source, prediction in zip(inputs, output, strict=True):
            values, result = source.split(), prediction.split()
            if values[0] == "1":
                beds.append({"id": f"SIM-{len(beds)+1:02d}", "rows": []})
            def value(index):
                return None if values[index+1] == "NA" else float(values[index+1])
            beds[-1]["rows"].append(dict(hour=int(value(39)), hr=value(0),
                spo2=value(1), temp=value(2), sbp=value(3), resp=value(6),
                raw=float(result[0]), risk=float(result[1]),
                **dict(zip(("delivered", "active", "reentry", "escalation", "recovery", "timeout"),
                           (bool(int(x)) for x in result[2:])))))
        payload = dict(summary=summary, beds=beds, verified_utc=datetime.now(timezone.utc).isoformat())
        with LOCK:
            STATE.clear()
            STATE.update(status="complete", message="QNX replay verified.", data=payload)
    except Exception as exc:
        with LOCK:
            STATE.clear()
            STATE.update(status="error", message=f"QNX replay failed: {exc}")


class Handler(BaseHTTPRequestHandler):
    def json(self, code, data):
        raw = json.dumps(data, allow_nan=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(raw)

    def allowed(self):
        return self.headers.get("Host") in (f"127.0.0.1:{self.server.server_port}",
                                            f"localhost:{self.server.server_port}")

    def do_GET(self):
        if not self.allowed():
            return self.json(403, {"message": "Local host required."})
        if self.path == "/api/qnx":
            with LOCK:
                return self.json(200, STATE)
        filename = STATIC.get(self.path.split("?")[0])
        if filename is None:
            return self.json(404, {"message": "Not found."})
        raw = (ROOT/"frontend_stiched"/"legacy"/filename).read_bytes()
        mime = {".html": "text/html", ".css": "text/css", ".js": "text/javascript"}
        self.send_response(200)
        self.send_header("Content-Type", mime[Path(filename).suffix] + "; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self):
        origin = self.headers.get("Origin")
        if (not self.allowed() or
                origin not in (None, f"http://127.0.0.1:{self.server.server_port}",
                               f"http://localhost:{self.server.server_port}") or
                self.headers.get("X-QNX-Replay") != "1"):
            return self.json(403, {"message": "Local dashboard required."})
        if self.path != "/api/qnx/run":
            return self.json(404, {"message": "Not found."})
        with LOCK:
            if STATE["status"] == "running":
                return self.json(409, {"message": "A replay is already running."})
            STATE.clear()
            STATE.update(status="running", message="Booting QNX and verifying synthetic replay…")
        threading.Thread(target=evaluate, daemon=True).start()
        self.json(202, {"status": "running"})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    os.chdir(ROOT)
    print(f"QNX dashboard at http://127.0.0.1:{args.port}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()

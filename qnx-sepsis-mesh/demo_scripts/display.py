"""Read-only display workstation. No target administration or data files."""
import json
import math
import socket
import ssl
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOMS = {"bed": ("192.168.56.10", 8767), "nurse": ("192.168.57.10", 8768)}
ASSETS = {"/": ("icu_bedside_and_nurse.html", "text/html"),
          "/icu.css": ("icu.css", "text/css"), "/icu.js": ("icu.js", "text/javascript")}
VITALS = ("hr", "map", "o2sat", "temp", "lactate", "resp")


def require(ok):
    if not ok:
        raise ValueError("invalid snapshot")


def numeric(x, low=-1e9, high=1e9):
    require(x is None or (type(x) in (float, int) and math.isfinite(x) and low <= x <= high))
    return x


def snapshot(d, transit_ms=0):
    """Whitelist display fields and check consistency across the entire ring."""
    require(type(d) is dict)
    if d.get("ring_count") == 0:
        return {"state": "waiting"}
    for k in ("icu_hour", "ring_count", "sample_ms_ago", "replay_interval_ms",
              "sirs", "sirs_known", "qsofa", "qsofa_known"):
        require(type(d[k]) is int and d[k] >= 0)
    require(10 <= d["replay_interval_ms"] <= 3600000)
    remaining = max(4000, 3*d["replay_interval_ms"]) - d["sample_ms_ago"] - transit_ms
    if remaining <= 0:
        return {"state": "stale"}
    require(d["alarm_level"] in ("NORMAL", "WARNING", "CRITICAL", "UNKNOWN"))
    require(d["mode"] in ("AI_EARLY_WARNING", "DETERMINISTIC_FALLBACK"))
    require(d["sirs"] <= d["sirs_known"] <= 4 and d["qsofa"] <= d["qsofa_known"] <= 3)
    require(d["shock_flag"] is None or (type(d["shock_flag"]) is int and d["shock_flag"] in (0, 1)))
    require(type(d["history"]) is list and 1 <= len(d["history"]) == d["ring_count"] <= 12)
    first = d["icu_hour"] - len(d["history"]) + 1
    require(first >= 1)
    history = []
    for hour, item in enumerate(d["history"], first):
        require(type(item) is dict and type(item["icu_hour"]) is int and item["icu_hour"] == hour)
        history.append(dict(icu_hour=hour, hr=numeric(item["hr"]), map=numeric(item["map"]),
                            ml_risk=numeric(item["ml_risk"], 0, 1)))
    fields = {k: numeric(d[k]) for k in VITALS}
    score = numeric(d["ml_risk"], 0, 1)
    require(all(history[-1][k] == d[k] for k in ("hr", "map", "ml_risk")))
    if d["mode"] == "AI_EARLY_WARNING":
        require(score is not None and type(d["active"]) is bool and type(d["delivered"]) is bool)
    else:
        require(score is None and d["active"] is None and d["delivered"] is None)
    return dict(state="replay", valid_ms=min(3500, remaining), history=history, ml_risk=score,
                **fields, **{k: d[k] for k in ("icu_hour", "active", "delivered", "sirs",
                            "sirs_known", "qsofa", "qsofa_known", "shock_flag", "alarm_level")})


class Feed:
    def __init__(self, folder, role):
        self.context = ssl.create_default_context(cafile=str(folder / "ca.pem"))
        self.context.minimum_version = ssl.TLSVersion.TLSv1_3
        self.context.verify_flags |= ssl.VERIFY_X509_STRICT
        self.context.load_cert_chain(folder / "cert.pem", folder / "key.pem")
        self.name = role + "-display.mesh"
        self.address = (ROOMS[role][0], 9443)
        self.lock = threading.Lock()

    def read(self):
        start = time.monotonic()
        if not self.lock.acquire(timeout=.2):
            raise TimeoutError()
        try:
            with socket.create_connection(self.address, timeout=1.5) as tcp:
                with self.context.wrap_socket(tcp, server_hostname=self.name) as stream:
                    line = bytearray()
                    while not line.endswith(b"\n"):
                        left = 2.5 - (time.monotonic() - start)
                        require(left > 0 and len(line) < 4096)
                        stream.settimeout(left)
                        part = stream.recv(4096 - len(line))
                        require(part)
                        line.extend(part)
            return snapshot(json.loads(line), int((time.monotonic() - start)*1000))
        finally:
            self.lock.release()


class Handler(BaseHTTPRequestHandler):
    server_version = "Monitor"
    sys_version = ""

    def setup(self):
        super().setup()
        self.connection.settimeout(4)

    def log_message(self, *args):
        pass

    def reply(self, status, body=b"", mime="text/plain"):
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'self'; "
                         "style-src 'self'; connect-src 'self'; base-uri 'none'; "
                         "frame-ancestors 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        host = f"{self.server.server_address[0]}:{self.server.server_port}"
        scheme = "https://" if self.server.tls else "http://"
        if (self.headers.get_all("Host") != [host] or
                self.headers.get("Origin") not in (None, scheme + host) or
                self.headers.get("Sec-Fetch-Site") not in (None, "none", "same-origin")):
            return self.reply(403)
        if self.path in self.server.assets:
            return self.reply(200, *self.server.assets[self.path])
        if self.path != "/api/observation":
            return self.reply(404)
        try:
            data = self.server.feed.read()
            body = json.dumps(data, allow_nan=False).encode()
        except (OSError, ValueError, KeyError, TypeError, OverflowError, RecursionError):
            return self.reply(503, b'{"state":"unavailable"}', "application/json")
        self.reply(200, body, "application/json")

    def do_POST(self):
        self.reply(405)

    do_PUT = do_DELETE = do_PATCH = do_OPTIONS = do_POST


class DisplayServer(ThreadingHTTPServer):
    def process_request_thread(self, request, client_address):
        if not self.tls:
            return super().process_request_thread(request, client_address)
        request.settimeout(5)
        try:
            with self.tls.wrap_socket(request, server_side=True) as stream:
                self.finish_request(stream, client_address)
        except OSError:
            request.close()


def make_server(folder, port=None, address="127.0.0.1", tls=None):
    if address != "127.0.0.1" and (not tls or tls.verify_mode != ssl.CERT_REQUIRED):
        raise ValueError("Network displays require mutual TLS")
    role = (folder / "role.txt").read_text(encoding="ascii").strip()
    feed = Feed(folder, role)
    assets = {}
    for path, (filename, mime) in ASSETS.items():
        content = (folder / filename).read_bytes()
        if path == "/":
            content = content.replace(b'data-view="bed"', f'data-view="{role}"'.encode())
        assets[path] = (content, mime)
    server = DisplayServer((address, ROOMS[role][1] if port is None else port), Handler)
    server.tls = tls
    server.assets, server.feed = assets, feed
    return server


if __name__ == "__main__":
    with make_server(Path(__file__).resolve().parent) as server:
        print(f"Open http://127.0.0.1:{server.server_port}/", flush=True)
        server.serve_forever()

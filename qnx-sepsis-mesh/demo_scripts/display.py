"""Read-only display workstation. No target administration or data files.

The bedside display is device-trusted. The nurse station also aggregates the
bed history, so it requires a signed-in monitoring account. Sessions lock after
10 idle minutes and expire after a 12-hour shift.
"""
import argparse
from datetime import datetime
import getpass
import hashlib
import hmac
from http.cookies import CookieError, SimpleCookie
import json
import math
import os
import re
import secrets
import socket
import ssl
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOMS = {"bed": ("192.168.56.10", 8767), "nurse": ("192.168.57.10", 8768)}
ASSETS = {"/": ("icu_bedside_and_nurse.html", "text/html"),
          "/icu.css": ("icu.css", "text/css"), "/icu.js": ("icu.js", "text/javascript")}
LOGIN_ASSETS = {"/login": ("icu_login.html", "text/html"), "/login.js": ("login.js", "text/javascript")}
VITALS = ("hr", "map", "o2sat", "temp", "lactate", "resp")

IDLE_S = 600            # idle auto-lock
SHIFT_S = 12 * 3600     # absolute session lifetime
USER_ID = re.compile(r"[a-z0-9][a-z0-9._-]{2,31}")
MIN_PASSWORD = 10
SCRYPT = dict(n=2 ** 14, r=8, p=1, dklen=32)
FAILURES, LOCKOUT_S, GLOBAL_PER_MIN = 5, 900, 20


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


# ---------------------------------------------------------------- accounts

def derive(password, salt):
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, maxmem=64 * 1024 * 1024, **SCRYPT)


def add_user(path, user, password):
    """Create or reset one monitoring account. Only a salted scrypt hash is stored."""
    if not USER_ID.fullmatch(user):
        raise ValueError("User ID: 3-32 lowercase letters, digits, dot, dash or underscore")
    if not MIN_PASSWORD <= len(password) <= 256:
        raise ValueError(f"Password must be {MIN_PASSWORD} to 256 characters")
    data = json.loads(path.read_text("utf-8")) if path.exists() else {"version": 1, "users": {}}
    salt = secrets.token_bytes(16)
    data["users"][user] = {"salt": salt.hex(), "scrypt": derive(password, salt).hex()}
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1), "utf-8")
    tmp.chmod(0o600)
    os.replace(tmp, path)


def audit(event, user, detail=""):
    shown = user if isinstance(user, str) and USER_ID.fullmatch(user) else "<invalid>"
    print(f"{datetime.now().isoformat(timespec='seconds')} AUTH {event} user={shown}{detail}",
          file=sys.stderr, flush=True)


class Denied(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class Accounts:
    def __init__(self, path):
        data = json.loads(path.read_text("utf-8"))
        if data.get("version") != 1:
            raise ValueError("Unsupported account file")
        self.users = {name: (bytes.fromhex(v["salt"]), bytes.fromhex(v["scrypt"]))
                      for name, v in data["users"].items() if USER_ID.fullmatch(name)}
        if not self.users:
            raise ValueError("No monitoring accounts")
        self.decoy = (secrets.token_bytes(16), secrets.token_bytes(32))
        self.idle, self.shift = IDLE_S, SHIFT_S
        self.lock = threading.Lock()
        self.failures, self.attempts, self.sessions = {}, [], {}

    @staticmethod
    def key(token):
        return hashlib.sha256(token.encode()).hexdigest()

    def login(self, user, password):
        if not isinstance(user, str) or not isinstance(password, str) or not 0 < len(password) <= 256:
            raise Denied(400, "Enter your user ID and password.")
        user = user.strip().lower()
        slot = user if USER_ID.fullmatch(user) else "<invalid>"
        now = time.monotonic()
        with self.lock:
            self.attempts = [t for t in self.attempts if now - t < 60]
            recent = [t for t in self.failures.get(slot, []) if now - t < LOCKOUT_S]
            self.failures[slot] = recent
            if len(self.attempts) >= GLOBAL_PER_MIN or len(recent) >= FAILURES:
                audit("locked", user)
                raise Denied(429, "Too many sign-in attempts. Try again later.")
            self.attempts.append(now)
        # Always derive, even for unknown IDs, so timing does not reveal accounts.
        salt, expected = self.users.get(user, self.decoy)
        ok = hmac.compare_digest(derive(password, salt), expected) and user in self.users
        with self.lock:
            if not ok:
                self.failures[slot].append(now)
                audit("failed", user)
                raise Denied(401, "Invalid user ID or password.")
            self.failures.pop(slot, None)
            token = secrets.token_urlsafe(32)
            self.sessions = {k: s for k, s in self.sessions.items() if self.alive(s, now)}
            self.sessions[self.key(token)] = dict(user=user, created=now, last=now)
        audit("signed-in", user)
        return token, user

    def alive(self, s, now):
        return now - s["last"] < self.idle and now - s["created"] < self.shift

    def check(self, token, touch=False):
        """Return (user, idle seconds left) for a live session, else None."""
        if not token:
            return None
        now = time.monotonic()
        with self.lock:
            key = self.key(token)
            s = self.sessions.get(key)
            if s is None:
                return None
            if not self.alive(s, now):
                del self.sessions[key]
                audit("locked-idle", s["user"])
                return None
            if touch:
                s["last"] = now
            return s["user"], int(min(self.idle - (now - s["last"]), self.shift - (now - s["created"])))

    def logout(self, token):
        with self.lock:
            s = self.sessions.pop(self.key(token), None) if token else None
        if s:
            audit("signed-out", s["user"])


# ---------------------------------------------------------------- HTTP

class Handler(BaseHTTPRequestHandler):
    server_version = "Monitor"
    sys_version = ""
    session_cookie = "sid"

    def setup(self):
        super().setup()
        self.connection.settimeout(4)

    def log_message(self, *args):
        pass

    def reply(self, status, body=b"", mime="text/plain", cookie=None):
        if isinstance(body, str):
            body = body.encode()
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
        if cookie is not None:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(body)

    def json(self, status, payload, cookie=None):
        self.reply(status, json.dumps(payload, allow_nan=False), "application/json", cookie)

    def origin(self):
        host = f"{self.server.server_address[0]}:{self.server.server_port}"
        return host, ("https://" if self.server.tls else "http://") + host

    def allowed(self):
        host, origin = self.origin()
        return (self.headers.get_all("Host") == [host] and
                self.headers.get("Origin") in (None, origin) and
                self.headers.get("Sec-Fetch-Site") in (None, "none", "same-origin"))

    def token(self):
        try:
            cookie = SimpleCookie(self.headers.get("Cookie", ""))
        except CookieError:
            return None
        return cookie[self.session_cookie].value if self.session_cookie in cookie else None

    def cookie(self, value, max_age=None):
        parts = [f"{self.session_cookie}={value}", "Path=/", "HttpOnly", "SameSite=Strict"]
        if max_age is not None:
            parts.append(f"Max-Age={max_age}")
        if self.server.tls:
            parts.append("Secure")
        return "; ".join(parts)

    def do_GET(self):
        if not self.allowed():
            return self.reply(403)
        accounts = self.server.accounts
        session = accounts.check(self.token()) if accounts else None
        if accounts and self.path == "/" and not session:
            return self.reply(200, *self.server.assets["/login"])
        if self.path in self.server.assets and self.path != "/login":
            return self.reply(200, *self.server.assets[self.path])
        if accounts and self.path == "/api/session":
            if not session:
                return self.json(401, {"state": "locked"})
            return self.json(200, {"user": session[0], "idle_s": session[1]})
        if self.path != "/api/observation":
            return self.reply(404)
        if accounts and not session:
            return self.json(401, {"state": "locked"})
        try:
            data = self.server.feed.read()
            body = json.dumps(data, allow_nan=False).encode()
        except (OSError, ValueError, KeyError, TypeError, OverflowError, RecursionError):
            return self.reply(503, b'{"state":"unavailable"}', "application/json")
        self.reply(200, body, "application/json")

    def do_POST(self):
        accounts = self.server.accounts
        if not accounts or self.path not in ("/api/login", "/api/logout", "/api/activity", "/api/ack"):
            return self.reply(405)
        # State changes need an explicit same-origin Origin and a JSON body: a
        # cross-site form cannot produce either, and the cookie is SameSite=Strict.
        if not self.allowed() or self.headers.get("Origin") != self.origin()[1]:
            return self.reply(403)
        if self.headers.get("Content-Type", "").split(";")[0].strip() != "application/json":
            return self.reply(415)
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            return self.reply(411)
        if not 0 <= length <= 1024:
            return self.reply(413)
        try:
            payload = json.loads(self.rfile.read(length) or b"{}")
        except (ValueError, UnicodeDecodeError):
            return self.json(400, {"error": "Invalid request."})
        if self.path == "/api/logout":
            accounts.logout(self.token())
            return self.json(200, {"state": "signed-out"}, self.cookie("", 0))
        if self.path == "/api/activity":
            session = accounts.check(self.token(), touch=True)
            if not session:
                return self.json(401, {"state": "locked"})
            return self.json(200, {"user": session[0], "idle_s": session[1]})
        if not isinstance(payload, dict):
            return self.json(400, {"error": "Invalid request."})
        if self.path == "/api/ack":
            # A critical alarm acknowledgement is a clinical action: it is
            # attributed to the signed-in nurse and kept in the audit trail.
            session = accounts.check(self.token(), touch=True)
            if not session:
                return self.json(401, {"state": "locked"})
            hour = payload.get("hour")
            if type(hour) is not int or not 0 <= hour <= 100000:
                return self.json(400, {"error": "Invalid request."})
            audit("acknowledged-critical", session[0], f" icu_hour={hour}")
            return self.json(200, {"user": session[0], "idle_s": session[1]})
        try:
            token, user = accounts.login(payload.get("user"), payload.get("password"))
        except Denied as denied:
            return self.json(denied.status, {"error": str(denied)})
        self.json(200, {"user": user}, self.cookie(token))

    def do_PUT(self):
        self.reply(405)

    do_DELETE = do_PATCH = do_OPTIONS = do_PUT


class DisplayServer(ThreadingHTTPServer):
    daemon_threads = True

    def process_request_thread(self, request, client_address):
        if not self.tls:
            return super().process_request_thread(request, client_address)
        request.settimeout(5)
        try:
            with self.tls.wrap_socket(request, server_side=True) as stream:
                self.finish_request(stream, client_address)
        except OSError:
            request.close()


def make_server(folder, port=None, address="127.0.0.1", tls=None, accounts=None):
    if address != "127.0.0.1" and (not tls or tls.verify_mode != ssl.CERT_REQUIRED):
        raise ValueError("Network displays require mutual TLS")
    role = (folder / "role.txt").read_text(encoding="ascii").strip()
    feed = Feed(folder, role)
    assets = {}
    for path, (filename, mime) in (ASSETS | (LOGIN_ASSETS if role == "nurse" else {})).items():
        content = (folder / filename).read_bytes()
        if path == "/":
            content = content.replace(b'data-view="bed"', f'data-view="{role}"'.encode())
        assets[path] = (content, mime)
    users = None
    if role == "nurse":
        path = Path(accounts) if accounts else folder / "users.json"
        if not path.exists():
            raise ValueError("The nurse station needs a monitoring account. "
                             "Run: python display.py --add-user <user-id>")
        users = Accounts(path)
    server = DisplayServer((address, ROOMS[role][1] if port is None else port), Handler)
    server.tls = tls
    server.assets, server.feed, server.accounts = assets, feed, users
    return server


def main():
    here = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--add-user", metavar="USER_ID",
                        help="Create or reset a nurse-station monitoring account, then exit")
    args = parser.parse_args()
    if args.add_user:
        if (here / "role.txt").read_text(encoding="ascii").strip() != "nurse":
            raise SystemExit("Only the nurse station display uses monitoring accounts")
        password = getpass.getpass("New password: ")
        if password != getpass.getpass("Repeat password: "):
            raise SystemExit("Passwords do not match")
        try:
            add_user(here / "users.json", args.add_user.strip().lower(), password)
        except ValueError as error:
            raise SystemExit(str(error))
        print("Account saved. Keep users.json on this workstation only.")
        return
    try:
        server = make_server(here)
    except ValueError as error:
        raise SystemExit(str(error))
    with server:
        print(f"Open http://127.0.0.1:{server.server_port}/", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()

"""Nurse-station research gateway: paper retrieval and local OCR only.

A standalone HTTP service for the nurse workstation's reference screen. It never
touches the sepsis telemetry, the QNX bridge or the patient ring. Retrieval and
OCR run locally; only the question plus already-retrieved paper excerpts leave
for Groq, exactly as the sepsis display path does not. Loopback HTTP by default;
a private LAN interface requires mutual TLS, like the monitoring displays.
"""
import argparse
import json
import ssl
from http.server import ThreadingHTTPServer
from pathlib import Path

from nurse_assistant import NurseAssistant
from nurse_index import project_root
from display import Accounts, Handler as AuthHandler

ASSETS = {"/": ("nurse_assistant.html", "text/html"),
          "/login": ("icu_login.html", "text/html"),
          "/login.js": ("login.js", "text/javascript"),
          "/icu.css": ("icu.css", "text/css"),
          "/nurse_assistant.css": ("nurse_assistant.css", "text/css"),
          "/nurse_assistant.js": ("nurse_assistant.js", "text/javascript")}
UPLOAD_TYPES = ("application/pdf", "image/png", "image/jpeg", "image/webp")
MAX_UPLOAD = 8 * 1024 * 1024


class Handler(AuthHandler):
    # Cookies span ports. Keep research and monitoring sessions independent.
    session_cookie = "research_sid"
    server_version = "NurseGateway"
    sys_version = ""

    def setup(self):
        super().setup()
        self.connection.settimeout(90)

    def log_message(self, *args):
        pass

    def reply(self, status, body=b"", mime="text/plain", cookie=None):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Permissions-Policy", "geolocation=(), microphone=(), camera=()")
        self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'self'; "
                         "style-src 'self'; connect-src 'self'; img-src 'self' data:; "
                         "base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
        if cookie is not None:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def json(self, status, payload, cookie=None):
        self.reply(status, json.dumps(payload, allow_nan=False), "application/json", cookie)

    def allowed(self):
        # A user opening the monitor's link crosses ports. Only the top-level
        # document navigation may be same-site. API calls stay same-origin.
        host, _ = self.origin()
        return super().allowed() or (
            self.command == "GET" and self.path == "/" and
            self.headers.get_all("Host") == [host] and "Origin" not in self.headers and
            self.headers.get("Sec-Fetch-Site") == "same-site" and
            self.headers.get("Sec-Fetch-Mode") == "navigate" and
            self.headers.get("Sec-Fetch-Dest") == "document")

    def read_body(self, limit):
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            return None
        if (not 0 < length <= limit or self.headers.get("Transfer-Encoding")
                or len(self.headers.get_all("Content-Length", [])) != 1):
            return None
        data = self.rfile.read(length)
        return data if len(data) == length else None

    def do_GET(self):
        if not self.allowed():
            return self.reply(403)
        if self.path in ("/", "/api/session", "/icu.css", "/login.js"):
            return super().do_GET()
        if not self.server.accounts.check(self.token()):
            return self.json(401, {"state": "locked"})
        if self.path in self.server.assets and self.path != "/login":
            return self.reply(200, *self.server.assets[self.path])
        if self.path == "/api/status":
            return self.json(200, self.server.assistant.status())
        return self.reply(404)

    do_HEAD = do_GET

    def do_POST(self):
        if not self.allowed() or self.headers.get_all("Origin") != [self.origin()[1]]:
            return self.reply(403)
        if self.path in ("/api/login", "/api/logout", "/api/activity"):
            return super().do_POST()
        if self.path not in ("/api/ask", "/api/extract"):
            return self.reply(404)
        if not self.server.accounts.check(self.token(), touch=True):
            return self.json(401, {"state": "locked"})
        assistant = self.server.assistant
        ask = self.path == "/api/ask"
        slot = assistant.chat_slot if ask else assistant.ocr_slot
        if not slot.acquire(blocking=False):
            return self.json(429, {"error": "A request is in progress. Try again shortly."})
        try:
            return self.handle_ask() if ask else self.handle_extract()
        finally:
            slot.release()

    def handle_ask(self):
        assistant = self.server.assistant
        if not assistant.reserve():
            return self.json(429, {"error": "Too many requests. Wait a moment and try again."})
        if (self.headers.get("Content-Type", "").split(";")[0].strip() != "application/json"):
            return self.json(415, {"error": "Send application/json."})
        raw = self.read_body(64 * 1024)
        if raw is None:
            return self.json(413, {"error": "Request too large."})
        try:
            payload = json.loads(raw)
            question = payload["question"] if isinstance(payload, dict) else None
            result = assistant.answer(question)
        except ValueError as error:
            return self.json(400, {"error": str(error)})
        except (KeyError, TypeError, json.JSONDecodeError):
            return self.json(400, {"error": "Send a JSON body with a 'question' field."})
        self.send_result(result)

    def send_result(self, result):
        if not self.server.accounts.check(self.token()):
            return self.json(401, {"state": "locked"})
        self.json(200, result)

    def handle_extract(self):
        assistant = self.server.assistant
        if not assistant.reserve():
            return self.json(429, {"error": "Too many requests. Wait a moment and try again."})
        content_type = self.headers.get("Content-Type", "").split(";")[0].strip()
        if content_type not in UPLOAD_TYPES:
            return self.json(415, {"error": "Upload a PDF, PNG, JPEG or WebP document."})
        raw = self.read_body(MAX_UPLOAD)
        if raw is None:
            return self.json(413, {"error": "Upload must be between 1 byte and 8 MB."})
        try:
            result = assistant.extract(raw, content_type)
        except ValueError as error:
            return self.json(400, {"error": str(error)})
        self.send_result(result)

    def do_PUT(self):
        self.reply(405)

    do_DELETE = do_PATCH = do_OPTIONS = do_PUT


class GatewayServer(ThreadingHTTPServer):
    daemon_threads = True

    def process_request_thread(self, request, client_address):
        if not self.tls:
            return super().process_request_thread(request, client_address)
        request.settimeout(10)
        try:
            with self.tls.wrap_socket(request, server_side=True) as stream:
                self.finish_request(stream, client_address)
        except OSError:
            request.close()


def mutual_tls(folder):
    """Reuse a screens.py enrollment folder's nurse identity for LAN binding."""
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    ctx.verify_mode = ssl.CERT_REQUIRED
    ctx.verify_flags |= ssl.VERIFY_X509_STRICT
    ctx.load_cert_chain(folder / "nurse.crt", folder / "nurse.key")
    ctx.load_verify_locations(folder / "nurse-trust.pem")
    return ctx


def make_server(assistant, assets_dir, address="127.0.0.1", port=8769, tls_folder=None, accounts=None):
    if address != "127.0.0.1" and tls_folder is None:
        raise ValueError("A LAN gateway requires mutual TLS enrollment (--tls-folder)")
    assets = {}
    for path, (filename, mime) in ASSETS.items():
        assets[path] = ((assets_dir / filename).read_bytes(), mime)
    login, mime = assets["/login"]
    assets["/login"] = (login.replace(b"monitor patients", b"open research tools")
                        .replace(b"Monitoring console", b"Research library and OCR")
                        .replace(b"Patient data stays hidden until you sign in", b"Separate research session"), mime)
    users = Accounts(accounts or project_root() / "qnx-sepsis-mesh/build/monitor/nurse_view/users.json")
    tls = mutual_tls(tls_folder) if tls_folder else None
    server = GatewayServer((address, port), Handler)
    server.tls = tls
    server.public_host = address
    server.assets = assets
    server.assistant = assistant
    server.accounts = users
    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lan", help="Private nurse-gateway IPv4 address (requires --tls-folder)")
    parser.add_argument("--port", type=int, default=8769)
    parser.add_argument("--tls-folder", type=Path,
                        help="screens.py enrollment folder holding nurse.crt / nurse.key / nurse-trust.pem")
    parser.add_argument("--assets", type=Path, help="Directory holding the gateway HTML/CSS/JS")
    args = parser.parse_args()
    if args.lan and not args.tls_folder:
        parser.error("--lan requires --tls-folder with the nurse identity")

    root = project_root()
    assets_dir = args.assets or (root / "frontend_stiched")
    assistant = NurseAssistant(root=root)
    status = assistant.status()
    if not status["papers"]:
        print("Warning: no paper index found. Run nurse_index.py first.", flush=True)
    server = make_server(assistant, assets_dir, address=args.lan or "127.0.0.1",
                         port=args.port, tls_folder=args.tls_folder)
    scheme = "https" if server.tls else "http"
    with server:
        print(f"Nurse research gateway on {scheme}://{server.public_host}:{server.server_port}/", flush=True)
        print(f"Papers: {status['papers']}  Chunks: {status['chunks']}  "
              f"Answers: {'Groq' if status['generation_ready'] else 'sources only'}  "
              f"OCR: local", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()

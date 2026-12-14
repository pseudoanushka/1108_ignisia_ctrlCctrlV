"""Browser and local TLS contract tests using a recorded QNX guest response."""
import http.client
import json
from pathlib import Path
import socketserver
import ssl
import sys
import tempfile
import threading
from playwright.sync_api import expect, sync_playwright

mesh = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(mesh / "demo_scripts"))
import display

build = mesh / "build"
bundles = build / "monitor"
data = json.loads((build / "capture.json").read_bytes())


class Endpoint(socketserver.BaseRequestHandler):
    def handle(self):
        try:
            with self.server.context.wrap_socket(self.request, server_side=True) as stream:
                stream.sendall(json.dumps(self.server.data).encode() + b"\n")
        except OSError:
            pass


def check_http(port, path, status, method="GET", **headers):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=4)
    conn.request(method, path, headers=headers)
    response = conn.getresponse()
    body = response.read()
    assert response.status == status, (path, response.status)
    assert response.getheader("Cache-Control") == "no-store"
    assert "frame-ancestors 'none'" in response.getheader("Content-Security-Policy")
    assert not response.getheader("Access-Control-Allow-Origin")
    conn.close()
    return body


USER, PASSWORD = "nurse.test", "correct horse battery"


def post(port, path, body, cookie=None, origin="same"):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=8)
    headers = {"Content-Type": "application/json"}
    if origin:
        headers["Origin"] = f"http://127.0.0.1:{port}" if origin == "same" else origin
    if cookie:
        headers["Cookie"] = cookie
    conn.request("POST", path, body=json.dumps(body), headers=headers)
    response = conn.getresponse()
    result = response.status, response.getheader("Set-Cookie") or "", response.read()
    conn.close()
    return result


def check_accounts(port):
    """Nurse station: no patient data before sign-in, and sign-in is hardened."""
    check_http(port, "/api/observation", 401)
    check_http(port, "/api/session", 401)
    assert b'id="loginForm"' in check_http(port, "/", 200)
    assert b"vitals" not in check_http(port, "/", 200)
    assert post(port, "/api/login", {"user": USER, "password": "wrong password"})[0] == 401
    assert post(port, "/api/login", {"user": USER, "password": PASSWORD}, origin=None)[0] == 403
    assert post(port, "/api/login", {"user": USER, "password": PASSWORD},
                origin="http://invalid.example")[0] == 403
    for _ in range(5):
        assert post(port, "/api/login", {"user": "ghost.user", "password": "x" * 12})[0] == 401
    assert post(port, "/api/login", {"user": "ghost.user", "password": "x" * 12})[0] == 429
    status, cookie, _ = post(port, "/api/login", {"user": USER, "password": PASSWORD})
    assert status == 200 and "HttpOnly" in cookie and "SameSite=Strict" in cookie, cookie
    session = cookie.split(";")[0]
    assert json.loads(check_http(port, "/api/session", 200, Cookie=session))["user"] == USER
    # Alarm acknowledgements are attributed, so they need a live session.
    assert post(port, "/api/ack", {"hour": 12})[0] == 401
    assert post(port, "/api/ack", {"hour": "12"}, cookie=session)[0] == 400
    assert post(port, "/api/ack", {"hour": 12}, cookie=session)[0] == 200
    assert post(port, "/api/logout", {}, cookie=session)[0] == 200
    check_http(port, "/api/observation", 401, Cookie=session)
    status, cookie, _ = post(port, "/api/login", {"user": USER, "password": PASSWORD})
    return cookie.split(";")[0]


def sign_in(page):
    expect(page.locator("#loginForm")).to_be_visible(timeout=6000)
    assert not page.locator("#vitals").count()
    page.fill("#user", USER)
    page.fill("#password", PASSWORD)
    page.click("#signin")


def check(browser, role, guest):
    source = bundles / guest / "display"
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.minimum_version = ssl.TLSVersion.TLSv1_3
    tls.verify_mode = ssl.CERT_REQUIRED
    tls.load_verify_locations(source / "ca.pem")
    tls.load_cert_chain(source / "cert.pem", source / "key.pem")
    temp = tempfile.TemporaryDirectory()
    accounts = None
    if role == "nurse":
        accounts = Path(temp.name) / "users.json"
        display.add_user(accounts, USER, PASSWORD)
    with temp, socketserver.TCPServer(("127.0.0.1", 0), Endpoint) as peer, \
         display.make_server(bundles / (role + "_view"), 0, accounts=accounts) as server:
        peer.context = tls
        peer.data = data
        server.feed.address = peer.server_address
        for service in [peer, server]:
            threading.Thread(target=service.serve_forever, daemon=True).start()
        try:
            port = server.server_port
            check_http(port, "/", 403, Host="invalid.example")
            check_http(port, "/api/observation", 403, Origin="https://invalid.example")
            check_http(port, "/api/observation", 405, method="POST")
            for path in ("/key.pem", "/api/qnx/run", "/role.txt", "/?role=nurse", "/login", "/users.json"):
                check_http(port, path, 404)
            auth = {}
            if role == "nurse":
                auth = {"Cookie": check_accounts(port)}
            else:
                check_http(port, "/api/login", 405, method="POST")
            payload = json.loads(check_http(port, "/api/observation", 200, **auth))
            assert payload["state"] == "replay" and len(payload["history"]) == 12
            assert not {"patient_id", "wcet_us", "ring_count", "replay_interval_ms"} & payload.keys()
            other = "bed" if role == "nurse" else "nurse"
            wrong = bundles / (other + "_view")
            client = display.Feed(bundles / (role + "_view"), role)
            client.address = peer.server_address
            client.context.load_cert_chain(wrong / "cert.pem", wrong / "key.pem")
            try:
                client.read()
            except (OSError, ValueError):
                pass
            else:
                raise AssertionError("cross-role identity accepted")
            errors = []
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(f"http://127.0.0.1:{port}/#{other}")
            if role == "nurse":
                page.screenshot(path=build / "nurse-login.png")
                sign_in(page)
                expect(page.locator("#who")).to_contain_text(USER, timeout=6000)
            expect(page.locator("#risk")).to_contain_text("%", timeout=6000)
            assert page.locator("html").get_attribute("data-view") == role
            # Bedside stays display-only. Research opens separately on the nurse view.
            assert page.locator("button, input, select, form").count() == (role == "nurse")
            assert page.locator("a#research").count() == (role == "nurse")
            assert page.locator("#session").is_visible() == (role == "nurse")
            assert page.locator(".nurse").is_visible() == (role == "nurse")
            assert page.locator("#rows tr").count() == (12 if role == "nurse" else 0)
            assert page.locator("#risk").inner_text() == f"{data['ml_risk']*100:.1f}%"
            assert page.evaluate("document.body.scrollWidth <= innerWidth")
            page.screenshot(path=build / (role + ".png"), full_page=True)
            # Critical: the bedside escalates visually only; the nurse station
            # raises one notification that a single tap silences for the episode.
            peer.data = dict(data, alarm_level="CRITICAL")
            expect(page.locator("html")).to_have_attribute("data-alarm", "critical", timeout=6000)
            if role == "nurse":
                expect(page.locator("#alarm")).to_be_visible(timeout=6000)
                assert page.title().startswith("‼ Critical")
                page.screenshot(path=build / "nurse-critical.png")
                page.route("**/api/ack", lambda route: route.fulfill(status=503), times=1)
                page.click("#alarm")
                expect(page.locator("#alarm button")).to_contain_text("Retry")
                expect(page.locator("#notification")).not_to_contain_text("acknowledged")
                page.click("#alarm")
                expect(page.locator("#alarm")).to_have_count(0)
                expect(page.locator("#notification")).to_contain_text("acknowledged")
                expect(page.locator("#sound")).to_have_text("Alarm sound on")
            else:
                page.screenshot(path=build / "bed-critical.png")
            page.wait_for_timeout(2500)
            assert not page.locator("#alarm").count() and not page.title().startswith("‼")
            peer.data = data
            restored = "warning" if data["active"] else data["alarm_level"].lower()
            expect(page.locator("html")).to_have_attribute("data-alarm", restored, timeout=6000)
            if role == "nurse":
                expect(page.locator("#notification")).not_to_contain_text("acknowledged")
            page.set_viewport_size({"width":390, "height":844})
            assert page.evaluate("document.body.scrollWidth <= innerWidth")
            peer.data = dict(data, sample_ms_ago=99999999)
            expect(page.locator("#headline")).to_contain_text("paused")
            assert page.locator("#hr b").inner_text() == "—" and page.locator("#rows tr").count() == 0
            peer.data = dict(data, history=data["history"][::-1])
            check_http(port, "/api/observation", 503, **auth)
            expect(page.locator("#headline")).to_contain_text("unavailable")
            if role == "nurse":
                page.click("#signout")
                expect(page.locator("#loginForm")).to_be_visible(timeout=6000)
                server.accounts.idle = 5
                sign_in(page)
                expect(page.locator("#idlewarn")).to_contain_text("Screen locks in", timeout=6000)
                expect(page.locator("#loginForm")).to_be_visible(timeout=10000)
            assert not errors, errors
            page.close()
            extra = ", sign-in, lockout, sign-out and idle lock" if role == "nurse" else ""
            print(role, "TLS identity, HTTP restrictions, desktop, mobile, stale and invalid input" + extra + " passed")
        finally:
            server.shutdown()
            peer.shutdown()


if __name__ == "__main__":
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        check(browser, "bed", "bed_01")
        check(browser, "nurse", "nurse_station")
        browser.close()

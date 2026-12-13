"""Browser and local TLS contract tests using a recorded QNX guest response."""
import http.client
import json
from pathlib import Path
import socketserver
import ssl
import sys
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


def check(browser, role, guest):
    source = bundles / guest / "display"
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.minimum_version = ssl.TLSVersion.TLSv1_3
    tls.verify_mode = ssl.CERT_REQUIRED
    tls.load_verify_locations(source / "ca.pem")
    tls.load_cert_chain(source / "cert.pem", source / "key.pem")
    with socketserver.TCPServer(("127.0.0.1", 0), Endpoint) as peer, \
         display.make_server(bundles / (role + "_view"), 0) as server:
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
            for path in ("/key.pem", "/api/qnx/run", "/role.txt", "/?role=nurse"):
                check_http(port, path, 404)
            payload = json.loads(check_http(port, "/api/observation", 200))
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
            expect(page.locator("#risk")).to_contain_text("%", timeout=6000)
            assert page.locator("html").get_attribute("data-view") == role
            assert page.locator("button, input, select, form, a").count() == 0
            assert page.locator(".nurse").is_visible() == (role == "nurse")
            assert page.locator("#rows tr").count() == (12 if role == "nurse" else 0)
            assert page.locator("#risk").inner_text() == f"{data['ml_risk']*100:.1f}%"
            assert page.evaluate("document.body.scrollWidth <= innerWidth")
            page.screenshot(path=build / (role + ".png"), full_page=True)
            page.set_viewport_size({"width":390, "height":844})
            assert page.evaluate("document.body.scrollWidth <= innerWidth")
            peer.data = dict(data, sample_ms_ago=99999999)
            expect(page.locator("#headline")).to_contain_text("paused")
            assert page.locator("#hr b").inner_text() == "—" and page.locator("#rows tr").count() == 0
            peer.data = dict(data, history=data["history"][::-1])
            check_http(port, "/api/observation", 503)
            expect(page.locator("#headline")).to_contain_text("unavailable")
            assert not errors, errors
            page.close()
            print(role, "TLS identity, HTTP restrictions, desktop, mobile, stale and invalid input passed")
        finally:
            server.shutdown()
            peer.shutdown()


if __name__ == "__main__":
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        check(browser, "bed", "bed_01")
        check(browser, "nurse", "nurse_station")
        browser.close()

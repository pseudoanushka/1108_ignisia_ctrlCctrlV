"""Verify two simultaneous HTTPS displays with disposable client identities."""
import sys
import tempfile
import threading
from pathlib import Path
from contextlib import ExitStack
from playwright.sync_api import expect, sync_playwright, Error
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "demo_scripts"))
from screens import IPv4Address, build, context, make_server, provision
from display import add_user

with tempfile.TemporaryDirectory(dir=build) as temp, ExitStack() as stack, sync_playwright() as p:
    folder = Path(temp)
    roles = ("bed", "nurse")
    provision(folder, {r: IPv4Address("127.0.0.1") for r in roles})
    add_user(folder / "users.json", "nurse.test", "correct horse battery")
    browser = p.chromium.launch()
    pages = []
    for role in roles:
        server = stack.enter_context(make_server(build / "monitor" / (role + "_view"),
                                                 port=0, tls=context(folder, role),
                                                 accounts=folder / "users.json"))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        stack.callback(server.shutdown)
        origin = f"https://127.0.0.1:{server.server_port}"
        for client in roles:
            # Chromium's isolated test profile lacks the temporary browser CA.
            page = browser.new_page(ignore_https_errors=True, client_certificates=[{
                "origin": origin, "pfxPath": str(folder / (client + ".p12")),
                "passphrase": (folder / (client + "-password.txt")).read_text()}])
            try:
                page.goto(origin, timeout=8000)
            except Error:
                if client == role:
                    raise
            if client != role:
                assert not page.locator("#vitals").count()
                page.close()
                continue
            if role == "nurse":
                # The nurse station shows nothing until a monitoring account signs in.
                assert not page.locator("#vitals").count()
                page.fill("#user", "nurse.test")
                page.fill("#password", "correct horse battery")
                page.click("#signin")
                # The Secure, HttpOnly session cookie must survive the HTTPS redirect.
                expect(page.locator("#who")).to_contain_text("nurse.test", timeout=8000)
            expect(page.locator("#vitals .reading")).to_have_count(6, timeout=8000)
            pages.append(page)
    assert [page.locator("html").get_attribute("data-view") for page in pages] == list(roles)
    browser.close()
    print("Both screens open simultaneously, cross-role certificates rejected, "
          "nurse station gated by sign-in over HTTPS")

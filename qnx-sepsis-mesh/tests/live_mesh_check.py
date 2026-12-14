"""Read-only acceptance check against the two running QNX VMs.

Start before manually launching the prepared 12-hour Site A sample at five
seconds per row on a fresh bedside encounter. Does not launch or alter guests.
Browser legs are loopback HTTP; all three QNX transport legs retain mutual TLS.
"""
from contextlib import ExitStack
from datetime import datetime, timezone
import hashlib
import json
import secrets
import tempfile
from pathlib import Path
import sys
import threading
import time

from playwright.sync_api import expect, sync_playwright

mesh = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(mesh / "demo_scripts"))
from display import add_user, make_server


def main():
    build = mesh / "build"
    expected = json.loads((build / "capture.json").read_bytes())
    assert len(expected["history"]) == 12
    sample = (build / "sample.psv").read_bytes()
    assert hashlib.sha256(sample).hexdigest() == "a29881a5116ce07b446050ebf1d532c42162579796ae10e1541fd1a5c89079b1"
    errors = []
    completed = {}
    seen = {role: set() for role in ("bed", "nurse")}
    with sync_playwright() as p, ExitStack() as stack:
        # Exercise the real login flow without reading or resetting operator credentials.
        accounts = Path(stack.enter_context(tempfile.TemporaryDirectory(dir=build))) / "users.json"
        password = secrets.token_urlsafe(24)
        add_user(accounts, "acceptance.test", password)
        browser = p.chromium.launch()
        stack.callback(browser.close)
        servers, pages = {}, {}
        for role in seen:
            server = stack.enter_context(make_server(build / "monitor" / (role + "_view"), 0,
                                                     accounts=accounts))
            threading.Thread(target=server.serve_forever, daemon=True).start()
            stack.callback(server.shutdown)
            servers[role] = server
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(f"http://127.0.0.1:{server.server_port}/")
            if role == "nurse":
                expect(page.locator("#loginForm")).to_be_visible()
                assert not page.locator("#vitals").count()
                page.fill("#user", "acceptance.test")
                page.fill("#password", password)
                page.click("#signin")
                expect(page.locator("#who")).to_contain_text("acceptance.test")
                expect(page.locator("#signout")).to_be_visible()
            else:
                assert page.locator("button, input, select, form, a").count() == 0
            assert page.locator("html").get_attribute("data-view") == role
            pages[role] = page
        print("READY: both browser views connected to real QNX TLS feeds", flush=True)
        deadline = time.monotonic() + 180
        while len(completed) != 2 and time.monotonic() < deadline:
            for role, server in servers.items():
                try:
                    data = server.feed.read()
                except (OSError, ValueError):
                    continue
                if data["state"] != "replay":
                    continue
                if data["ml_risk"] is None:
                    continue
                seen[role].add(data["icu_hour"])
                if data["icu_hour"] != expected["icu_hour"] or role in completed:
                    continue
                assert data["history"] == expected["history"], role
                for key in ("hr", "map", "o2sat", "temp", "lactate", "resp", "ml_risk"):
                    assert data[key] == expected[key], (role, key)
                page = pages[role]
                expect(page.locator("#risk")).to_have_text(f"{data['ml_risk']*100:.1f}%", timeout=4000)
                if role == "nurse":
                    expect(page.locator("#rows tr")).to_have_count(12)
                assert page.evaluate("document.body.scrollWidth <= innerWidth")
                page.screenshot(path=build / ("live_" + role + ".png"), full_page=True)
                page.set_viewport_size({"width": 390, "height": 844})
                assert page.evaluate("document.body.scrollWidth <= innerWidth")
                completed[role] = True
                print(role, "12 hours match saved QNX reference; browser verified", flush=True)
            time.sleep(.3)
        assert len(completed) == 2, "Timed out before both final snapshots"
        for role, page in pages.items():
            expect(page.locator("#headline")).to_contain_text("paused", timeout=25000)
            assert page.locator("#hr b").inner_text() == "\u2014"
            assert page.locator("#rows tr").count() == 0
            assert servers[role].feed.read()["state"] == "stale"
        assert not errors, errors
    report = dict(timestamp_utc=datetime.now(timezone.utc).isoformat(),
                  sample_sha256=hashlib.sha256(sample).hexdigest(),
                  hours_seen={role: sorted(hours) for role, hours in seen.items()},
                  reference_history_hours=12, real_vm_tls_feeds=True,
                  browser_transport="loopback HTTP", reference_parity=True,
                  both_roles=True, desktop_mobile=True, stale_clears_values=True,
                  page_errors=errors)
    (build / "live_mesh_report.json").write_text(json.dumps(report, indent=2) + "\n")
    print("PASS: two-VM replay, browser parity, and stale clearing", flush=True)


if __name__ == "__main__":
    main()

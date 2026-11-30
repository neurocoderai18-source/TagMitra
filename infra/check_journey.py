"""Exercise the local app in an isolated Edge profile with fictional data only."""
import json
import os
import re
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from urllib.request import urlopen
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]

def exercise(origin, ec2=False):
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge",headless=True)
        context = browser.new_context(geolocation={"latitude":18.8011,"longitude":73.2854,"accuracy":12},
                                      permissions=["geolocation"],viewport={"width":390,"height":844})
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(origin)
        expect(page.locator("#account")).to_have_text("Sign in / create account")
        page.locator("#account").click()
        page.get_by_role("button",name="Create an account" if ec2 else "Create a local account").click()
        password = secrets.token_urlsafe(20)
        page.get_by_label("Email or account name" if ec2 else "Local username").fill("journey-test")
        page.get_by_label("Password (12 or more characters)").fill(password)
        page.get_by_role("button",name="Create account",exact=True).click()
        expect(page.locator("#setup")).to_be_visible()
        page.locator("#editVehicle").click()
        page.get_by_label("Vehicle ID used by your toll source").fill("CAR-TEST")
        page.get_by_label("FASTag issuer").select_option("icici")
        page.get_by_role("button",name="Save vehicle").click()
        expect(page.locator("#tripVehicle")).to_have_value("CAR-TEST")
        page.locator("#setupFeed").click()
        page.get_by_role("button",name="Create feed key").click()
        expect(page.locator("#dialogBody")).to_contain_text("X-Feed-Key:")
        page.get_by_role("button",name="Close",exact=True).click()
        page.locator("#localDemo").click()
        expect(page.locator("#gpsStatus")).to_contain_text("Sample provider activity" if ec2 else "Synthetic provider feed")
        expect(page.locator("#finding")).to_have_text("GPS needed before choosing a charge",timeout=15000)
        page.locator("#gpsStart").click()
        page.get_by_role("button",name="Allow GPS for this trip").click()
        context.set_geolocation({"latitude":18.80111,"longitude":73.28541,"accuracy":12})
        expect(page.locator("#gpsStatus")).to_contain_text("Near-plaza fix received",timeout=15000)
        expect(page.locator("#finding")).to_contain_text("Dispute",timeout=15000)
        expect(page.locator("#verdict")).to_contain_text("File a complaint")
        expect(page.locator("#charges")).to_contain_text("GPS supports crossing")
        expect(page.locator("#charges")).to_contain_text("Dispute this debit")
        expect(page.locator("#history")).to_contain_text("Paired phone fix")
        page.locator("#gpsStop").click()
        expect(page.locator("#gpsStatus")).to_contain_text("off")
        # Deny at browser level as well as using the application's skip button.
        cdp = context.new_cdp_session(page)
        cdp.send("Browser.setPermission", {"permission":{"name":"geolocation"},"setting":"denied",
                                          "origin":origin,"browserContextId":cdp.send("Target.getTargetInfo")["targetInfo"]["browserContextId"]})
        page.locator("#gpsStart").click()
        page.get_by_role("button",name="Allow GPS for this trip").click()
        expect(page.locator("#gpsStatus")).to_contain_text("declined",timeout=10000)
        with page.expect_download() as download:
            page.locator("#download").click()
        case = json.loads(Path(download.value.path()).read_bytes())
        assert case["decision"]["flagged"].endswith("-B") and len(case["history"])>=2, case
        expect(page.locator("#complaint")).to_contain_text("Prepare complaint for")
        page.locator("#complaint").click()
        expect(page.get_by_label("Transaction summary")).to_have_value(re.compile(("SAMPLE" if ec2 else "LOCAL")+"-.*-B"))
        portal = page.get_by_role("link",name="Open ICICI FASTag portal")
        expect(portal).to_have_attribute("rel","noopener noreferrer")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        # Intercept the external handoff so no test request reaches an issuer.
        context.route("https://myfastag.icicibank.com/**",lambda route: route.fulfill(body="Issuer test destination"))
        with page.expect_popup() as popup: portal.click()
        popup.value.wait_for_load_state()
        assert popup.value.url=="https://myfastag.icicibank.com/CUSTLOGIN/Default.aspx"
        popup.value.close()
        page.get_by_role("button",name="Close",exact=True).click()
        page.locator("#account").click()
        expect(page.locator("#setup")).to_be_hidden()
        page.locator("#account").click()
        page.get_by_label("Email or account name" if ec2 else "Local username").fill("journey-test")
        page.get_by_label("Password (12 or more characters)").fill(password)
        page.get_by_role("button",name="Sign in",exact=True).click()
        expect(page.locator("#money")).to_contain_text("175")
        expect(page.locator("#gpsStatus")).to_contain_text("off")
        assert not errors, errors
        browser.close()

if __name__=="__main__":
    ec2 = "--ec2" in sys.argv
    with tempfile.TemporaryDirectory() as folder:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0))
            port = sock.getsockname()[1]
        origin = f"http://127.0.0.1:{port}"
        server = subprocess.Popen([sys.executable,"-X","utf8","fleet/ec2_server.py" if ec2 else "fleet/preview.py"],cwd=ROOT,
            env=dict(os.environ,**({"TAGMITRA_PORT":str(port),"TAGMITRA_STATE":folder} if ec2 else {"GHOST_PORT":str(port),"GHOST_PREVIEW_STATE":folder})),
            stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            for _ in range(50):
                try:
                    with urlopen(origin+"/api/config",timeout=1): break
                except OSError: time.sleep(.1)
            exercise(origin,ec2)
            print("Passed "+("EC2" if ec2 else "local")+" private account, vehicle, provider feed, phone GPS, case, dispute link and sign-out checks.")
        finally:
            server.terminate()
            server.wait(timeout=5)

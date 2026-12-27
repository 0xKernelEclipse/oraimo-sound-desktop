"""Drive the real UI against the real buds and verify every control by API readback.

The server must be running. Needs the optional Playwright package, using the
installed Edge (channel="msedge") so no browser download is required:

    pip install playwright
    python test_ui.py

Every write is checked through /api/state, /api/eq or /api/keys, and the finally
block restores ANC, game mode, spatial audio, the EQ mode and the key table.
"""

import json
import urllib.request

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8737"


def api(path, body=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(
        BASE + path, data=data, method="POST" if body is not None else "GET",
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=60) as res:
        return json.loads(res.read())


def state():
    return api("/api/state")


def eq():
    return api("/api/eq")


def keys():
    return api("/api/keys")


def idle(page):
    page.wait_for_function("() => document.body.dataset.busy !== '1'", timeout=30000)
    page.wait_for_timeout(250)


start = state()
start_eq = eq()["eq"]["mode"]
start_keys = keys()["keys"]
print("start:", start["anc"], start["game"], start["space"], "eq", start_eq)

try:
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page(viewport={"width": 492, "height": 1000})
        page.goto(BASE + "/", wait_until="networkidle")
        page.wait_for_timeout(1200)

        # --- Root Device tab + Search and Pair + Me tab ---------------
        assert page.is_visible("#screen-devices")
        assert page.is_visible("#bottomNav")
        assert "Oraimo Sound Desktop" in page.text_content("#topTitle")
        assert page.is_visible("#devicesTabList .dev-card")
        print("PASS Device tab")

        page.click("#addDeviceBtn")
        page.wait_for_selector("#screen-search")
        page.wait_for_selector("#searchResults .search-port-card", timeout=15000)
        print("PASS Search and Pair")
        page.click("#backBtn")
        page.wait_for_timeout(300)

        page.click("#navMe")
        page.wait_for_selector("#screen-me")
        page.click("#meLanguage")
        page.wait_for_selector('#langList [data-lang="fr"]')
        page.click('#langList [data-lang="fr"]')
        page.click("#saveLang")
        page.wait_for_selector("#screen-me")
        assert "Paramètres" in page.text_content("#screen-me")
        # Restore English
        page.click("#meLanguage")
        page.click('#langList [data-lang="en"]')
        page.click("#saveLang")
        page.wait_for_selector("#screen-me")
        print("PASS Language save & restore")

        page.click("#meAbout")
        page.wait_for_selector("#screen-about")
        assert "V1.3.3" in page.text_content("#screen-about")
        page.click("#backBtn")
        print("PASS About oraimo sound")

        page.click("#meStatement")
        page.wait_for_selector("#screen-statement")
        page.click("#stmtWithdraw")
        page.wait_for_selector("#withdrawSheet")
        page.click("#cancelWithdraw")
        page.click("#backBtn")
        print("PASS Statement")

        page.click("#navDevice")
        page.wait_for_selector("#devicesTabList .dev-card")
        page.click("#devicesTabList .dev-card")
        page.wait_for_selector("#screen-home")
        idle(page)
        print("PASS Enter device control")

        # --- ANC -------------------------------------------------------
        page.click('.mode[data-mode="0"]')
        idle(page)
        assert state()["anc"] == 0, state()
        assert page.get_attribute('.mode[data-mode="0"]', "aria-pressed") == "true"
        print("PASS ANC Off")

        page.click('.mode[data-mode="2"]')
        idle(page)
        assert state()["anc"] == 2, state()
        print("PASS ANC Transparency")

        page.click('.mode[data-mode="1"]')
        idle(page)
        assert state()["anc"] == 1, state()
        print("PASS ANC Noise Cancellation")

        # --- Game mode -------------------------------------------------
        page.click("#gameSwitch")
        idle(page)
        assert state()["game"] is True, state()
        assert page.get_attribute("#gameSwitch", "aria-checked") == "true"
        print("PASS Game on")

        page.click("#gameSwitch")
        idle(page)
        assert state()["game"] is False, state()
        print("PASS Game off")

        # --- Spatial audio --------------------------------------------
        page.click("#spaceSwitch")
        idle(page)
        assert state()["space"] is True, state()
        print("PASS Sound360 on")

        page.click("#spaceSwitch")
        idle(page)
        assert state()["space"] is False, state()
        print("PASS Sound360 off")

        # --- Equalizer presets + node dots ----------------------------
        page.click("#toEq")
        page.wait_for_selector(".preset")
        assert page.locator("#eqChart circle").count() == 7
        page.click('.preset[data-mode="3"]')
        idle(page)
        assert eq()["eq"]["mode"] == 3, eq()["eq"]
        print("PASS EQ Rock + 7 node dots")

        page.click('.preset[data-mode="1"]')
        idle(page)
        assert eq()["eq"]["mode"] == 1, eq()["eq"]
        print("PASS EQ Standard restore")

        # --- Custom equalizer -----------------------------------------
        page.click("#createEq")
        page.wait_for_selector(".vslide")
        col = page.locator(".vslide").nth(2)
        col.focus()
        for _ in range(4):
            page.keyboard.press("ArrowUp")
        page.wait_for_timeout(300)
        page.click("#saveEq")
        idle(page)
        custom = eq()["custom"]
        assert eq()["eq"]["mode"] == 6, eq()["eq"]
        assert custom and custom[-1]["values"][2] != 0, custom
        created = custom[-1]
        print("PASS Custom EQ created", created["values"])

        page.hover(f'.preset[data-custom="{created["index"]}"]')
        page.wait_for_timeout(200)
        page.click(f'.preset[data-custom="{created["index"]}"] .delete')
        page.wait_for_timeout(300)
        page.click("#confirmDelete")
        idle(page)
        assert all(c["index"] != created["index"] for c in eq()["custom"]), eq()["custom"]
        print("PASS Custom EQ deleted")

        page.click('.preset[data-mode="1"]')
        idle(page)
        assert eq()["eq"]["mode"] == 1, eq()["eq"]
        print("PASS EQ Standard after delete")

        # --- Touch control --------------------------------------------
        page.click("#backBtn")
        page.wait_for_timeout(400)
        page.click("#toKeys")
        page.wait_for_selector(".keyrow")
        page.click("#keyPicker")
        page.wait_for_timeout(300)
        page.click('#actionList [data-mode="0"]')
        idle(page)
        left = {k["gesture"]: k["action"] for k in keys()["keys"] if k["ear"] == 1}
        assert left == {1: 0, 2: 0, 3: 0}, left
        assert page.text_content("#keyMode").strip() == "None"
        print("PASS Left None")

        page.click("#keyPicker")
        page.wait_for_timeout(300)
        page.click('#actionList [data-mode="1"]')
        idle(page)
        left = {k["gesture"]: k["action"] for k in keys()["keys"] if k["ear"] == 1}
        assert left == {1: 0, 2: 5, 3: 3}, left
        print("PASS Left Music control")

        # --- Firmware update ------------------------------------------
        page.click("#backBtn")
        page.wait_for_timeout(400)
        page.click("#toFirmware")
        page.wait_for_selector("#fwNoUpdate:not([hidden])", timeout=15000)
        assert "No available update" in page.text_content("#fwNoUpdate")
        print("PASS Firmware Update")

        # --- Device screen -------------------------------------------
        page.click("#backBtn")
        page.wait_for_timeout(400)
        page.click("#toDevice")
        page.wait_for_selector(".device-card")
        rows = page.locator(".device-card").count()
        assert rows == 4, rows
        assert "SpaceBuds Neo+" in page.text_content("#deviceName")
        print("PASS Device info")

        # --- Product image (tap the earbud photo) ---------------------
        page.click("#backBtn")
        page.wait_for_timeout(400)
        page.click("#headset")
        page.wait_for_timeout(300)
        assert page.text_content("#topTitle").strip() == "Product Image"
        assert page.is_visible("#screen-product .product-photo")
        photo_ok = page.evaluate(
            "() => { const i = document.querySelector('#screen-product .product-photo');"
            " return i.complete && i.naturalWidth > 0; }"
        )
        assert photo_ok, "product photo did not load"
        print("PASS Product Image")

        page.click("#backBtn")
        page.wait_for_timeout(300)
        assert page.is_visible("#screen-home")
        page.click("#backBtn")
        page.wait_for_timeout(300)
        assert page.is_visible("#screen-devices")
        print("PASS back to devices tab")

        browser.close()
finally:
    # Leave the buds exactly where they started.
    api("/api/eq", {"mode": start_eq, "values": [0] * 10})
    for entry in start_keys:
        api("/api/keys", {"ear": entry["ear"], "gesture": entry["gesture"], "action": entry["action"]})
    api("/api/anc", {"mode": start["anc"]})
    api("/api/game", {"on": start["game"]})
    api("/api/space", {"on": start["space"]})
    end = state()
    assert end["anc"] == start["anc"] and end["game"] == start["game"] and end["space"] == start["space"], end
    print("restored:", end["anc"], end["game"], end["space"], "eq", eq()["eq"]["mode"])
    print("E2E OK")

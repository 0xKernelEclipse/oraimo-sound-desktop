"""Exercise every HTTP route against the live buds and print what came back.

Each route is called through the running server, so the server must be up. The
script restores anything it changes.
"""

import json
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8737"


def call(method, path, body=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(
        BASE + path, data=data, method=method, headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(req, timeout=40) as res:
            return res.status, json.loads(res.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read() or b"{}")


def show(label, status, payload):
    print(f"\n--- {label}  [{status}]")
    print(json.dumps(payload))


# Starting state, so everything can be restored.
status, state = call("GET", "/api/state")
show("GET /api/state", status, state)
start_space = state["space"]
start_anc = state["anc"]
start_game = state["game"]

status, payload = call("GET", "/api/eq")
show("GET /api/eq", status, payload)
start_eq = payload["eq"]

status, payload = call("GET", "/api/keys")
show("GET /api/keys", status, payload)
start_keys = payload["keys"]

# Equalizer: move to Rock, read back, return to the starting mode.
status, payload = call("POST", "/api/eq", {"mode": 3})
show("POST /api/eq mode=3", status, payload)
assert payload["eq"]["mode"] == 3, payload

# Custom curve: app edits 7 bands, device stores 10.
curve = [7, 4, -2, 0, 3, -5, 6, 0, 0, 0]
status, payload = call("POST", "/api/eq", {"mode": 6, "values": curve})
show("POST /api/eq mode=6 custom", status, payload)
assert payload["eq"]["mode"] == 6 and payload["eq"]["values"] == curve, payload

if start_eq["mode"] == 6:
    status, payload = call("POST", "/api/eq", {"mode": 6, "values": start_eq["values"]})
else:
    status, payload = call("POST", "/api/eq", {"mode": start_eq["mode"]})
show(f"restore EQ mode={start_eq['mode']}", status, payload)

# Spatial audio round trip.
status, payload = call("POST", "/api/space", {"on": not start_space})
show(f"POST /api/space on={not start_space}", status, payload)
assert payload["space"] is (not start_space), payload
status, payload = call("POST", "/api/space", {"on": start_space})
show("restore spatial audio", status, payload)
assert payload["space"] is start_space, payload

# Key mode round trip on the left ear, then restore the exact original table.
status, payload = call("POST", "/api/keys/mode", {"ear": 1, "mode": 0})
show("POST /api/keys/mode left=None", status, payload)
left = {(k["gesture"]): k["action"] for k in payload["keys"] if k["ear"] == 1}
assert left == {1: 0, 2: 0, 3: 0}, payload
assert payload["ear_modes"]["1"] == 0, payload

status, payload = call("POST", "/api/keys/mode", {"ear": 1, "mode": 2})
show("POST /api/keys/mode left=Volume", status, payload)
left = {(k["gesture"]): k["action"] for k in payload["keys"] if k["ear"] == 1}
assert left == {1: 0, 2: 10, 3: 9}, payload
assert payload["ear_modes"]["1"] == 2, payload

# Restore every key entry through the single-gesture route.
for entry in start_keys:
    status, payload = call(
        "POST",
        "/api/keys",
        {"ear": entry["ear"], "gesture": entry["gesture"], "action": entry["action"]},
    )
show("restore key table", status, payload)
got = sorted((k["ear"], k["gesture"], k["action"]) for k in payload["keys"])
want = sorted((k["ear"], k["gesture"], k["action"]) for k in start_keys)
assert got == want, (got, want)

# ANC round trip through the HTTP layer, ending where it started.
for mode in (2, 0, start_anc):
    status, payload = call("POST", "/api/anc", {"mode": mode})
    show(f"POST /api/anc {mode}", status, payload)
    assert payload["anc"] == mode, payload

# Game mode round trip.
status, payload = call("POST", "/api/game", {"on": not start_game})
show(f"POST /api/game on={not start_game}", status, payload)
assert payload["game"] is (not start_game), payload
status, payload = call("POST", "/api/game", {"on": start_game})
show("restore game mode", status, payload)
assert payload["game"] is start_game, payload

# Device info is read only.
status, payload = call("GET", "/api/device")
show("GET /api/device", status, payload)
assert payload["info"]["firmware"], payload

# Validation must reject bad input without touching the device.
status, payload = call("POST", "/api/anc", {"mode": 9})
show("POST /api/anc mode=9 (must be 400)", status, payload)
assert status == 400, (status, payload)

status, payload = call("POST", "/api/eq", {"mode": 6, "values": [1, 2, 3]})
show("POST /api/eq short curve (must be 400)", status, payload)
assert status == 400, (status, payload)

status, payload = call("POST", "/api/keys/mode", {"ear": 1, "mode": 9})
show("POST /api/keys/mode mode=9 (must be 400)", status, payload)
assert status == 400, (status, payload)

status, payload = call("POST", "/api/space", {"on": "yes"})
show("POST /api/space non-bool (must be 400)", status, payload)
assert status == 400, (status, payload)

# Final state must match the start.
status, state = call("GET", "/api/state")
show("GET /api/state final", status, state)
assert state["anc"] == start_anc, state
assert state["game"] == start_game, state
assert state["space"] == start_space, state

# Unbind closes the link and polling must not reopen it; reconnect restores.
status, payload = call("POST", "/api/unbind")
show("POST /api/unbind", status, payload)
assert payload["connected"] is False, payload

status, payload = call("GET", "/api/state")
show("GET /api/state while unbound", status, payload)
assert payload["connected"] is False, payload

status, payload = call("POST", "/api/reconnect")
show("POST /api/reconnect", status, payload)
assert payload["connected"] is True, payload
assert payload["anc"] == start_anc, payload
assert payload["game"] == start_game, payload

print("\nALL HTTP ROUTES OK")

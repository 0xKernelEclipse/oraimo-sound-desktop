"""
Optional Windows/Desktop System Tray & Global Hotkey Companion for oraimo Sound Desktop.

Runs cleanly alongside `server.py` (uses only stdlib + optional `pystray`, `pillow`, `keyboard`).
Install optional extras with:
    pip install pystray pillow keyboard
"""

from __future__ import annotations

import json
import os
import urllib.request
import webbrowser
from pathlib import Path

import runtime_paths

ROOT = runtime_paths.PACKAGE_DIR
SETTINGS_PATH = runtime_paths.DATA_DIR / "settings.json"
HOST = "127.0.0.1"

DEFAULT_SHORTCUTS = {
    "anc_cycle": "Ctrl+Alt+A",
    "game_toggle": "Ctrl+Alt+G",
    "open_app": "Ctrl+Alt+O",
}


def api_base() -> str:
    raw = os.environ.get("SPACEBUDS_WEB_PORT", "8737").strip() or "8737"
    try:
        port = int(raw)
        if not 1 <= port <= 65535:
            raise ValueError
    except ValueError:
        port = 8737
    return f"http://{HOST}:{port}"


def load_shortcuts(path: Path | None = None) -> dict[str, str]:
    shortcuts = dict(DEFAULT_SHORTCUTS)
    try:
        raw = json.loads((path or SETTINGS_PATH).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return shortcuts
    if isinstance(raw, dict) and isinstance(raw.get("shortcuts"), dict):
        for key in DEFAULT_SHORTCUTS:
            val = raw["shortcuts"].get(key)
            if isinstance(val, str) and val.strip():
                shortcuts[key] = val.strip()
    return shortcuts


def hotkey_combo(combo: str) -> str | None:
    """Convert a settings shortcut such as `Ctrl+Alt+A` to `keyboard` syntax."""
    parts = [p.strip().lower() for p in str(combo or "").split("+") if p.strip()]
    if not parts:
        return None
    aliases = {"control": "ctrl", "win": "windows", "cmd": "windows", "super": "windows"}
    return "+".join(aliases.get(p, p) for p in parts)


def _post(path: str, body: dict) -> dict:
    req = urllib.request.Request(
        api_base() + path,
        data=json.dumps(body).encode(),
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=5) as r:
        return json.loads(r.read())


def _get(path: str) -> dict:
    with urllib.request.urlopen(api_base() + path, timeout=5) as r:
        return json.loads(r.read())


def cycle_anc() -> None:
    try:
        st = _get("/api/state")
        if st.get("connected"):
            nxt = {0: 1, 1: 2, 2: 0}.get(st.get("anc"), 1)
            _post("/api/anc", {"mode": nxt})
    except Exception:
        pass


def toggle_game() -> None:
    try:
        st = _get("/api/state")
        if st.get("connected"):
            _post("/api/game", {"on": not bool(st.get("game"))})
    except Exception:
        pass


def main() -> int:
    try:
        import pystray
        from PIL import Image, ImageDraw
    except ImportError:
        print("Optional tray dependencies missing. Install with: pip install pystray pillow keyboard")
        return 1

    try:
        import keyboard

        api = api_base()
        shortcuts = load_shortcuts()
        bindings = {
            "anc_cycle": lambda: cycle_anc(),
            "game_toggle": lambda: toggle_game(),
            "open_app": lambda: webbrowser.open(api + "/"),
        }
        for action, callback in bindings.items():
            combo = hotkey_combo(shortcuts.get(action, ""))
            if not combo:
                continue
            try:
                keyboard.add_hotkey(combo, callback)
            except Exception as exc:
                print(f"Hotkey {action} ({shortcuts.get(action)!r}) unavailable: {exc}")
    except Exception as exc:
        print(f"Global hotkeys unavailable (tray still works): {exc}")

    img = Image.new("RGBA", (64, 64), (24, 28, 30, 255))
    d = ImageDraw.Draw(img)
    d.ellipse((10, 10, 54, 54), fill=(130, 230, 0, 255))
    d.ellipse((24, 24, 40, 40), fill=(16, 16, 16, 255))

    menu = pystray.Menu(
        pystray.MenuItem("Open oraimo sound", lambda: webbrowser.open(api_base() + "/"), default=True),
        pystray.MenuItem("Cycle ANC Mode", lambda: cycle_anc()),
        pystray.MenuItem("Toggle Game Mode", lambda: toggle_game()),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Quit Tray", lambda icon, item: icon.stop()),
    )
    icon = pystray.Icon("oraimo-sound", img, "oraimo sound Desktop", menu)
    icon.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

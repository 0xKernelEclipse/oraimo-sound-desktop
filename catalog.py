"""
Complete oraimo Sound device catalog & BLE beacon decoder.

Derived directly from the official oraimo sound APK (1.3.3):
- Product ID <-> Device Type table (`other.r.H` & `ra.g1`)
- Chipset protocol (`JL` JieLi RCSP vs `BT` Bluetrum AB Mate)
- OTA cloud type numbers (`other.r.G` + SpaceBuds Neo+ `323P` / `323P_MJL`)
- Color variant assets (`DeviceColorSelectActivity`, `other.r.E` / `r.J`, `ra.g1`)
- Live PAG animation manifest (`pag_flies_status.json`)
- Per-device capability flags & EQ presets (`CYDeviceBean`, `EqualizerActivity`, `ra.w`)
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import runtime_paths


ROOT_DIR = runtime_paths.PACKAGE_DIR
PRODUCTS_ASSETS_DIR = ROOT_DIR / "ui" / "assets" / "products"
LEGACY_ASSETS_DIR = ROOT_DIR / "ui" / "assets"
PAG_BASE_URL = "https://audio.oraimo.com/images/pag_files"

# BLE Manufacturer Company IDs used by oraimo TWS/Audio beacons
OR_BLE_COMPANY_IDS = (0x0942, 0x0301, 0x4301, 0x05D6)

# Standard 10-band center frequencies used by RCSP & AB Mate EQ payloads
EQ_FREQS = [31, 63, 125, 250, 500, 1000, 2000, 4000, 8000, 16000]
EQ_LABELS_7 = ["50", "100", "400", "1k", "2.5k", "6.3k", "16k"]

# Standard EQ preset curves (10 bands, dB; matches `ra.w` / `EqualizerActivity` / firmware)
PRESETS_STANDARD: list[dict[str, Any]] = [
    {"id": 1, "name": "Standard",  "key": "standard", "values": [0, 0, 0, 0, 0, 0, 0, 0, 0, 0]},
    {"id": 2, "name": "HavyBass™", "key": "bass",     "values": [4, 3, 2, 0, -2, -3, -2, 0, 2, 3]},
    {"id": 3, "name": "Rock",      "key": "rock",     "values": [3, 2, 0, -2, -3, -2, 0, 2, 4, 5]},
    {"id": 4, "name": "Jazz",      "key": "jazz",     "values": [-2, 0, 2, 3, 1, 0, 2, 4, 3, 2]},
    {"id": 5, "name": "Vocal",     "key": "vocal",    "values": [-4, -3, -2, 0, 3, 5, 4, 2, 0, -2]},
]

PRESETS_OPN_HEADSET: list[dict[str, Any]] = [
    {"id": 1, "name": "Standard",  "key": "standard", "values": [-2, -2, 1, 3, 4, 2, 1, 0, -1, 0]},
    {"id": 2, "name": "HavyBass™", "key": "bass",     "values": [10, 8, 5, 2, -2, -3, -1, 0, 2, 4]},
    {"id": 3, "name": "Rock",      "key": "rock",     "values": [3, 2, 0, -2, -3, -2, 1, 3, 5, 5]},
    {"id": 4, "name": "Jazz",      "key": "jazz",     "values": [-2, 0, 2, 3, 2, 0, 2, 4, 4, 2]},
    {"id": 5, "name": "Vocal",     "key": "vocal",    "values": [-3, -3, -1, 1, 4, 6, 4, 2, 0, -2]},
]

PRESET_BALANCE = {"id": 8, "name": "Balance", "key": "balance", "values": [-2, 0, -1, 1, 3, 3, 1, 0, -1, 0]}

PRESETS_SPEAKER: list[dict[str, Any]] = [
    {"id": 1, "name": "Movie", "key": "movie", "values": [4, 3, 0, -2, -3, -2, 0, 2, 3, 2]},
    {"id": 2, "name": "Music", "key": "music", "values": [3, 2, 0, -2, -3, -1, 1, 3, 4, 2]},
    {"id": 3, "name": "News",  "key": "news",  "values": [-4, -3, -2, 1, 4, 6, 4, 1, 0, 0]},
    {"id": 4, "name": "Sport", "key": "sport", "values": [2, 3, 1, -1, 0, 2, 4, 5, 3, 1]},
    {"id": 5, "name": "Night", "key": "night", "values": [-6, -4, -1, 2, 4, 5, 3, 0, -2, -4]},
    {"id": 8, "name": "Game",  "key": "game",  "values": [-2, 0, 1, 3, 3, 1, 0, 2, 3, 0]},
]

# Tuned by Tahsan / Hidden Artist EQ preset (`mode = 7` on supported firmware)
TAHSAN_HIDDEN_PRESET = {
    "id": 7,
    "name": "Tuned by Tahsan",
    "subtitle": "Signature EQ tuned by Tahsan",
    "section": "Hidden",
    "key": "tahsan",
    "values": [-2, -2, -1, 0, 1, 2, 3, 0, 0, 0],
}

# Product IDs whose BLE beacon byte[9] is direct 0-based color index (`ra.d.DATA_9`)
_DATA9_PRODUCT_IDS = {
    34, 37, 40, 41, 48, 49, 50, 52, 53, 54, 55, 56, 57,
    64, 65, 66, 4099, 4100, 4101, 4102, 4103, 4104,
    8195, 8196, 8197, 8198, 12291, 12292, 12297, 16391,
}
# Product IDs where color index = max(byte[9] - 1, 0) (`ra.d.DATA_9_MINUS_1_MIN_0`)
_DATA9_MINUS1_PRODUCT_IDS = {12294}

# Touch control action codes matching `ra.l1` / `jl_rcsp.KEY_FN`
KEY_FUNCTIONS = {
    0: "None",
    1: "Call Back",
    2: "Voice Assistant",
    3: "Previous Track",
    4: "Next Track",
    5: "Volume Up",
    6: "Volume Down",
    7: "Play / Pause",
    8: "Game Mode",
    9: "ANC Switch",
    10: "Hang Up Call",
    11: "Reject Call",
    12: "Voice Control",
}


def _find_asset(stem: str) -> str:
    """Resolve an APK drawable stem to an existing relative UI asset path."""
    for ext in (".png", ".webp", ".jpg"):
        p = PRODUCTS_ASSETS_DIR / f"{stem}{ext}"
        if p.exists():
            return f"assets/products/{stem}{ext}"
        p2 = LEGACY_ASSETS_DIR / f"{stem}{ext}"
        if p2.exists():
            return f"assets/{stem}{ext}"
    return f"assets/products/{stem}.png"


def _var(name: str, case_stem: str, left_stem: str = "", right_stem: str = "", pag: str = "") -> dict[str, str]:
    case_path = _find_asset(case_stem)
    return {
        "name": name,
        "case_img": case_path,
        "left_img": _find_asset(left_stem) if left_stem else case_path,
        "right_img": _find_asset(right_stem) if right_stem else case_path,
        "pag": pag,
    }


def _feat(
    *,
    anc: bool = False,
    adaptive_anc: bool = False,
    anc_adjust: bool = False,
    game_mode: bool = True,
    space_audio: bool = False,
    eq_switch: bool = False,
    default_havybass: bool = False,
    middle_east_eq: bool = False,
    hidden_eq: str = "",
    dual_device: bool = False,
    dual_device_info: bool = False,
    find_ear: bool = False,
    ear_detection: bool = False,
    ear_control: bool = True,
    key_setting: bool = False,
    edit_name: bool = False,
    tone_volume: bool = False,
    custom_tone: bool = False,
    ai_tone: bool = False,
    adaptive_volume: bool = False,
    led: bool = False,
    speaker: bool = False,
) -> dict[str, Any]:
    return {
        "anc": anc,
        "adaptive_anc": adaptive_anc,
        "anc_adjust": anc_adjust,
        "game_mode": game_mode,
        "space_audio": space_audio,
        "eq_switch": eq_switch,
        "default_havybass": default_havybass,
        "middle_east_eq": middle_east_eq,
        "hidden_eq": hidden_eq,
        "dual_device": dual_device,
        "dual_device_info": dual_device_info,
        "find_ear": find_ear,
        "ear_detection": ear_detection,
        "ear_control": ear_control,
        "key_setting": key_setting,
        "edit_name": edit_name,
        "tone_volume": tone_volume,
        "custom_tone": custom_tone,
        "ai_tone": ai_tone,
        "adaptive_volume": adaptive_volume,
        "led": led,
        "speaker": speaker,
    }


def _entry(
    device_type: int,
    product_ids: list[int],
    name: str,
    chip: str,
    ota_tn: str,
    form_factor: str,
    variants: list[dict[str, str]],
    *,
    features: dict[str, Any] | None = None,
    eq_style: str = "standard",
    aliases: list[str] | None = None,
    custom_spp_uuid: str | None = None,
) -> dict[str, Any]:
    pid = product_ids[0]
    color_rule = "data9_minus1" if pid in _DATA9_MINUS1_PRODUCT_IDS else ("data9" if pid in _DATA9_PRODUCT_IDS else "none")
    feat = features or _feat()
    return {
        "device_type": device_type,
        "product_id": pid,
        "product_ids": product_ids,
        "name": name,
        "chip": chip,  # "JL" or "BT"
        "ota_tn": ota_tn,
        "form_factor": form_factor,  # "in_ear" | "half_in_ear" | "open" | "headset" | "speaker"
        "beacon_color_rule": color_rule,
        "variants": variants,
        "features": feat,
        "eq_style": eq_style,
        "aliases": aliases or [],
        "custom_spp_uuid": custom_spp_uuid,
    }


# Complete catalog across all 47+ device models in oraimo sound 1.3.3
PRODUCTS: list[dict[str, Any]] = [
    # --- True Wireless (In-Ear / Half In-Ear) ---
    _entry(
        105, [1], "oraimo FreePods 4", "BT", "105", "in_ear",
        [_var("Black", "ic_device_105_close", "ic_ear_control_105_left", "ic_ear_control_105_right", "0x0001.pag")],
        features=_feat(anc=True, game_mode=True, ear_control=True),
        aliases=["FreePods 4", "oraimo FreePods 4"],
        # FreePods 4 uses standard SPP or custom UUID depending on batch; transport handles both
    ),
    _entry(
        10510, [16], "oraimo FreePods 4", "BT", "105D_Transparency", "in_ear",
        [_var("Black", "ic_device_105d_t_close", "ic_ear_control_105d_t_left", "ic_ear_control_105d_t_right", "0x0010.pag")],
        features=_feat(anc=True, game_mode=True, ear_control=True),
        aliases=["105D_Transparency"],
    ),
    _entry(
        1059, [9], "oraimo SpacePods", "BT", "105D_Custom", "in_ear",
        [_var("SpacePods", "ic_device_105d_close", "ic_ear_control_105d_left", "ic_ear_control_105d_right", "0x0009.pag")],
        features=_feat(anc=True, game_mode=True, hidden_eq="105d"),
        aliases=["SpacePods", "oraimo SpacePods"],
    ),
    _entry(
        104, [6], "oraimo FreePods 3C", "JL", "104DC", "in_ear",
        [
            _var("Black", "ic_device_104_black_close", "ic_ear_control_104_black_left", "ic_ear_control_104_black_right", "0x0006_1.pag"),
            _var("White", "ic_device_104_white_close", "ic_ear_control_104_white_left", "ic_ear_control_104_white_right", "0x0006_2.pag"),
        ],
        features=_feat(anc=False, game_mode=True, ear_control=True),
        aliases=["FreePods 3C"],
    ),
    _entry(
        108, [17], "oraimo FreePods Pro+", "JL", "108D", "in_ear",
        [_var("Gray", "ic_device_108_gray_close", "ic_ear_control_108_gray_left", "ic_ear_control_108_gray_right", "0x0011.pag")],
        features=_feat(anc=True, dual_device=True, game_mode=True),
        aliases=["FreePods Pro+", "oraimo FreePods Pro+"],
    ),
    _entry(
        330, [2], "oraimo FreePods Lite", "BT", "330", "in_ear",
        [
            _var("Black", "ic_device_330_black_close", "ic_ear_control_330_black_left", "ic_ear_control_330_black_right", "0x0002_1.pag"),
            _var("Blue",  "ic_device_330_blue_close",  "ic_ear_control_330_blue_left",  "ic_ear_control_330_blue_right",  "0x0002_2.pag"),
            _var("Gold",  "ic_device_330_close",       "ic_ear_control_330_left",       "ic_ear_control_330_right",       "0x0002_3.pag"),
        ],
        features=_feat(anc=False, game_mode=True),
        aliases=["FreePods Lite"],
    ),
    _entry(
        3300, [22], "oraimo FreePods Neo", "BT", "3300", "in_ear",
        [
            _var("Black", "ic_device_330s_black_close", "ic_ear_control_330s_black_left", "ic_ear_control_330s_black_right", "0x0016_1.pag"),
            _var("Blue",  "ic_device_330s_blue_close",  "ic_ear_control_330s_blue_left",  "ic_ear_control_330s_blue_right",  "0x0016_2.pag"),
            _var("Gold",  "ic_device_330s_gold_close",  "ic_ear_control_330s_gold_left",  "ic_ear_control_330s_gold_right",  "0x0016_3.pag"),
        ],
        features=_feat(anc=False, game_mode=True),
        aliases=["FreePods Neo"],
    ),
    _entry(
        3301, [24], "oraimo FreePods Neo", "BT", "3301", "in_ear",
        [
            _var("Black", "ic_device_330s_mjl_black_close", "ic_ear_control_330s_mjl_black_left", "ic_ear_control_330s_mjl_black_right", "0x0018_1.pag"),
            _var("Blue",  "ic_device_330s_mjl_blue_close",  "ic_ear_control_330s_mjl_blue_left",  "ic_ear_control_330s_mjl_black_right", "0x0018_2.pag"),
            _var("Gold",  "ic_device_330s_mjl_gold_close",  "ic_ear_control_330s_mjl_gold_left",  "ic_ear_control_330s_mjl_gold_right",  "0x0018_3.pag"),
        ],
        features=_feat(anc=False, game_mode=True, hidden_eq="tahsan"),
        aliases=["FreePods Neo (Tahsan)"],
    ),
    _entry(
        340, [19], "oraimo AirBuds 4", "JL", "340", "half_in_ear",
        [_var("Black", "ic_device_340_black_close", "ic_ear_control_340_black_left", "ic_ear_control_340_black_right", "0x0013.pag")],
        features=_feat(anc=False, game_mode=True),
        aliases=["AirBuds 4"],
    ),
    _entry(
        323, [34], "oraimo SpaceBuds Neo", "JL", "323", "in_ear",
        [
            _var("Black",       "ic_device_323_black_close",       "ic_ear_control_323_black_left",       "ic_ear_control_323_black_right",       "0x0022_1.pag"),
            _var("Black Green", "ic_device_323_black_green_close", "ic_ear_control_323_black_green_left", "ic_ear_control_323_black_green_right", "0x0022_2.pag"),
            _var("Green",       "ic_device_323_green_close",       "ic_ear_control_323_green_left",       "ic_ear_control_323_green_right",       "0x0022_3.pag"),
            _var("White",       "ic_device_323_white_close",       "ic_ear_control_323_white_left",       "ic_ear_control_323_white_right",       "0x0022_4.pag"),
        ],
        features=_feat(anc=False, dual_device=False, game_mode=True, ear_control=True),
        aliases=["SpaceBuds Neo"],
    ),
    _entry(
        3231, [37], "oraimo SpaceBuds Neo+", "JL", "323P", "in_ear",
        [
            _var("Obsidian Black", "ic_device_323p_black_close", "ic_ear_control_323p_black_left", "ic_ear_control_323p_black_right", "0x0025_1.pag"),
            _var("Space White",    "ic_device_323p_white_close", "ic_ear_control_323p_white_left", "ic_ear_control_323p_white_right", "0x0025_2.pag"),
        ],
        features=_feat(anc=True, space_audio=True, dual_device=False, game_mode=True, ear_control=True, hidden_eq="tahsan"),
        aliases=["SpaceBuds Neo+", "oraimo SpaceBuds Neo+"],
    ),
    _entry(
        3232, [41], "oraimo SpaceBuds Neo+", "JL", "323P_MJL", "in_ear",
        [_var("Edition", "device_323p_mjl_1", "device_323p_mjl_2", "device_323p_mjl_3", "0x0029.pag")],
        features=_feat(anc=True, space_audio=True, dual_device=False, game_mode=True, ear_control=True, hidden_eq="tahsan"),
        aliases=["SpaceBuds Neo+ Tahsan"],
    ),
    _entry(
        3233, [49], "oraimo SpaceBuds Air+", "JL", "323_SP", "in_ear",
        [_var("Black", "ic_device_323sp_black_close", "ic_ear_control_323sp_black_left", "ic_ear_control_323sp_black_right", "0x0031.pag")],
        features=_feat(anc=True, dual_device=False, edit_name=True, game_mode=True),
        aliases=["SpaceBuds Air+"],
    ),
    _entry(
        321, [64], "oraimo SpaceBuds Air", "BT", "321", "half_in_ear",
        [_var("Default", "device1_321_1", "device1_321_2", "device1_321_3", "0x0040.pag")],
        features=_feat(anc=False, tone_volume=True, find_ear=True, default_havybass=True, game_mode=True),
        aliases=["SpaceBuds Air"],
    ),
    _entry(
        324, [39], "oraimo SpaceBuds Lite", "BT", "324", "half_in_ear",
        [
            _var("Variant 1", "device1_324_1", "device1_324_2", "device1_324_3", "0x0027_1.pag"),
            _var("Variant 2", "device2_324_1", "device2_324_2", "device2_324_3", "0x0027_2.pag"),
            _var("Variant 3", "device3_324_1", "device3_324_2", "device3_324_3", "0x0027_3.pag"),
            _var("Variant 4", "device4_324_1", "device4_324_2", "device4_324_3", "0x0027_4.pag"),
            _var("Variant 5", "device5_324_1", "device5_324_2", "device5_324_3", "0x0027_5.pag"),
            _var("Variant 6", "device6_324_1", "device6_324_2", "device6_324_3", "0x0027_6.pag"),
            _var("Variant 7", "device7_324_1", "device7_324_2", "device7_324_3", "0x0027_7.pag"),
        ],
        features=_feat(anc=False, find_ear=True, edit_name=True, tone_volume=True, game_mode=True),
        aliases=["SpaceBuds Lite"],
    ),
    _entry(
        3240, [40], "oraimo SpaceBuds Lite", "BT", "3240", "half_in_ear",
        [
            _var("Variant 1", "ic_ear_324s_1_case", "ic_ear_324s_1_left", "ic_ear_324s_1_right", "0x0028_1.pag"),
            _var("Variant 2", "ic_ear_324s_2_case", "ic_ear_324s_2_left", "ic_ear_324s_2_right", "0x0028_2.pag"),
            _var("Variant 3", "ic_ear_324s_3_case", "ic_ear_324s_3_left", "ic_ear_324s_3_right", "0x0028_3.pag"),
        ],
        features=_feat(anc=False, find_ear=True, edit_name=True, tone_volume=True, game_mode=True),
        aliases=["SpaceBuds Lite 324S"],
    ),
    _entry(
        325, [52], "oraimo SpaceBuds Lite 2", "BT", "325", "in_ear",
        [
            _var(f"Variant {i}", f"device{i}_325_1", f"device{i}_325_2", f"device{i}_325_3", f"0x0034_{i}.pag")
            for i in range(1, 5)
        ],
        features=_feat(anc=False, middle_east_eq=True, find_ear=True, edit_name=True, tone_volume=True),
        eq_style="balance",
        aliases=["SpaceBuds Lite 2"],
    ),
    _entry(
        3251, [53], "oraimo SpaceBuds Air 2", "BT", "325S", "in_ear",
        [
            _var(f"Variant {i}", f"device{i}_325s_1", f"device{i}_325s_2", f"device{i}_325s_3", f"0x0035_{i}.pag")
            for i in range(1, 4)
        ],
        features=_feat(anc=False, middle_east_eq=True, find_ear=True, edit_name=True, tone_volume=True),
        eq_style="balance",
        aliases=["SpaceBuds Air 2"],
    ),
    _entry(
        3252, [54], "oraimo SpaceBuds Lite 2+", "BT", "325P", "in_ear",
        [
            _var("Variant 1", "device1_325p_1", "device1_325p_2", "device1_325p_3", "0x0036_1.pag"),
            _var("Variant 2", "device2_325p_1", "device2_325p_2", "device2_325p_3", "0x0036_2.pag"),
        ],
        features=_feat(anc=True, middle_east_eq=True, find_ear=True, edit_name=True, tone_volume=True),
        eq_style="balance",
        aliases=["SpaceBuds Lite 2+"],
    ),
    _entry(
        3253, [56], "oraimo SpaceBuds Lite 2", "BT", "325_FF", "in_ear",
        [_var("Default", "device_325_ff_1", "device_325_ff_2", "device_325_ff_3", "0x0038.pag")],
        features=_feat(anc=False, middle_east_eq=True, find_ear=True, edit_name=True, tone_volume=True),
        eq_style="balance",
    ),
    _entry(
        3254, [57], "oraimo SpaceBuds Air 2", "BT", "325S_FF", "in_ear",
        [_var("Default", "device_325s_ff_1", "device_325s_ff_2", "device_325s_ff_3", "0x0039.pag")],
        features=_feat(anc=False, middle_east_eq=True, find_ear=True, edit_name=True, tone_volume=True),
        eq_style="balance",
    ),
    _entry(
        625, [23], "oraimo SpaceBuds Z", "BT", "625", "in_ear",
        [
            _var("Black", "ic_device_620_black_close", "ic_ear_control_620_black_left", "ic_ear_control_620_black_right", "0x0017_1.pag"),
            _var("Gold",  "ic_device_620_bold_close",  "ic_ear_control_620_gold_left",  "ic_ear_control_620_gold_right",  "0x0017_2.pag"),
            _var("Blue 1","ic_device_620_blue1_close", "ic_ear_control_620_blue1_left", "ic_ear_control_620_blue1_right", "0x0017_3.pag"),
            _var("Blue 2","ic_device_620_blue2_close", "ic_ear_control_620_blue2_left", "ic_ear_control_620_blue2_right", "0x0017_4.pag"),
        ],
        features=_feat(anc=True, dual_device=True, game_mode=True),
        aliases=["SpaceBuds Z"],
    ),
    _entry(
        6251, [35], "oraimo SpaceBuds Z", "BT", "625_MJL", "in_ear",
        [
            _var("Black", "ic_device_620_mjl_black_close", "ic_ear_control_620_mjl_black_left", "ic_ear_control_620_mjl_black_right", "0x0023_1.pag"),
            _var("Gold",  "ic_device_620_mjl_gold_close",  "ic_ear_control_620_mjl_gold_left",  "ic_ear_control_620_mjl_gold_right",  "0x0023_2.pag"),
            _var("Blue 1","ic_device_620_mjl_blue1_close", "ic_ear_control_620_mjl_blue1_left", "ic_ear_control_620_mjl_blue1_right", "0x0023_3.pag"),
            _var("Blue 2","ic_device_620_mjl_blue2_close", "ic_ear_control_620_mjl_blue2_left", "ic_ear_control_620_mjl_blue2_right", "0x0023_4.pag"),
        ],
        features=_feat(anc=True, dual_device=True, game_mode=True, hidden_eq="tahsan"),
        aliases=["SpaceBuds Z (Tahsan)"],
    ),
    _entry(
        626, [36], "oraimo SpaceBuds N", "BT", "626", "in_ear",
        [
            _var("Black", "ic_device_626_black_close", "ic_ear_control_626_black_left", "ic_ear_control_626_black_right", "0x0024_1.pag"),
            _var("White", "ic_device_626_white_close", "ic_ear_control_626_white_left", "ic_ear_control_626_white_right", "0x0024_2.pag"),
        ],
        features=_feat(anc=True, dual_device=True, game_mode=True),
        aliases=["SpaceBuds N"],
    ),
    _entry(
        630, [21], "oraimo SpaceBuds", "JL", "630", "in_ear",
        [_var("Black", "ic_device_630_black_close", "ic_ear_control_630_black_left", "ic_ear_control_630_black_right", "0x0015.pag")],
        features=_feat(anc=True, anc_adjust=True, dual_device=True, custom_tone=True, game_mode=True),
        aliases=["SpaceBuds", "oraimo SpaceBuds"],
    ),
    _entry(
        6301, [25], "oraimo SpaceBuds", "JL", "630_Game", "in_ear",
        [_var("Black", "ic_device_630_black_close", "ic_ear_control_630_black_left", "ic_ear_control_630_black_right", "0x0019.pag")],
        features=_feat(anc=True, anc_adjust=True, dual_device=True, custom_tone=True, game_mode=True),
    ),
    _entry(
        6302, [32], "oraimo SpaceBuds", "JL", "630_Normal", "in_ear",
        [_var("Black", "ic_device_630_black_close", "ic_ear_control_630_black_left", "ic_ear_control_630_black_right", "0x0020.pag")],
        features=_feat(anc=True, anc_adjust=True, dual_device=True, custom_tone=True, game_mode=True),
    ),
    _entry(
        6303, [33], "oraimo SpaceBuds", "JL", "630_Game_Batch", "in_ear",
        [_var("Black", "ic_device_630_black_close", "ic_ear_control_630_black_left", "ic_ear_control_630_black_right", "0x0021.pag")],
        features=_feat(anc=True, anc_adjust=True, dual_device=True, custom_tone=True, game_mode=True),
    ),
    _entry(
        631, [50], "oraimo SpaceBuds 2", "JL", "631", "in_ear",
        [
            _var("Black",     "device_631_1",  "ic_ear_control_631_black_left", "ic_ear_control_631_black_right", "0x0032_1.pag"),
            _var("Variant 2", "device2_631_1", "device2_631_2",                 "device2_631_3",                 "0x0032_2.pag"),
            _var("Variant 3", "device3_631_1", "device3_631_2",                 "device3_631_3",                 "0x0032_3.pag"),
        ],
        features=_feat(anc=True, anc_adjust=True, dual_device=True, find_ear=True, edit_name=True, custom_tone=True, ai_tone=True, middle_east_eq=True, game_mode=True),
        eq_style="balance",
        aliases=["SpaceBuds 2"],
    ),
    _entry(
        6311, [55], "oraimo SpaceBuds Fit", "JL", "627S", "in_ear",
        [
            _var(f"Variant {i}", f"device{i}_627s_1", f"device{i}_627s_2", f"device{i}_627s_3", f"0x0037_{i}.pag")
            for i in range(1, 4)
        ],
        features=_feat(anc=True, anc_adjust=True, dual_device=True, dual_device_info=True, find_ear=True, edit_name=True, custom_tone=True, ai_tone=True, ear_detection=True, key_setting=True, game_mode=True),
        aliases=["SpaceBuds Fit", "627S"],
    ),
    _entry(
        6312, [65], "oraimo SpaceBuds 2", "JL", "631_Star", "half_in_ear",
        [
            _var("Variant 1", "device_631_star_1",  "device_631_star_2",  "device_631_star_3",  "0x0041_1.pag"),
            _var("Variant 2", "device2_631_star_1", "device2_631_star_2", "device2_631_star_3", "0x0041_2.pag"),
        ],
        features=_feat(anc=True, anc_adjust=True, space_audio=True, custom_tone=True, ai_tone=True, game_mode=True, led=True, dual_device=True, edit_name=True, find_ear=True, default_havybass=True, middle_east_eq=True),
        eq_style="balance",
        aliases=["631_Star"],
    ),
    _entry(
        620, [66], "oraimo SpaceBuds 2i", "JL", "OTW620", "in_ear",
        [
            _var(f"Variant {i}", f"device{i}_627s_1", f"device{i}_627s_2", f"device{i}_627s_3", f"0x0042_{min(i, 2)}.pag")
            for i in range(1, 4)
        ],
        features=_feat(anc=True, adaptive_anc=True, anc_adjust=True, space_audio=True, custom_tone=True, ai_tone=True, key_setting=True, game_mode=True, dual_device=True, dual_device_info=True, edit_name=True, find_ear=True, ear_detection=True, middle_east_eq=True),
        eq_style="balance",
        aliases=["SpaceBuds 2i", "OTW620"],
    ),
    _entry(
        930, [20], "oraimo SpaceBuds Pro", "BT", "930", "in_ear",
        [_var("Black", "ic_device_930_black_close", "ic_ear_control_930_black_left", "ic_ear_control_930_black_right", "0x0014.pag")],
        features=_feat(anc=True, dual_device=True, find_ear=True, game_mode=True),
        aliases=["SpaceBuds Pro"],
    ),
    _entry(
        931, [931], "oraimo SpaceBuds Pro 2", "BT", "931", "in_ear",
        [_var("Black", "ic_device_930_black_close", "ic_ear_control_930_black_left", "ic_ear_control_930_black_right", "")],
        features=_feat(anc=True, dual_device=True, dual_device_info=True, find_ear=True, edit_name=True, tone_volume=True, game_mode=True),
        aliases=["SpaceBuds Pro 2"],
    ),
    _entry(
        57421, [7], "oraimo Riff 2", "BT", "E04D", "in_ear",
        [_var("Black", "ic_device_e04d_close", "ic_ear_control_e04d_left", "ic_ear_control_e04d_right", "0x0007.pag")],
        features=_feat(anc=False, game_mode=True),
        aliases=["Riff 2", "E04D"],
    ),

    # --- Open-Ear Series ---
    _entry(
        371, [4099], "oraimo OpenSnap Air", "JL", "OPN371", "open",
        [
            _var("Variant 1", "device_371_1",  "device_371_2",  "device_371_3",  "0x1003_1.pag"),
            _var("Variant 2", "device2_371_1", "device2_371_2", "device2_371_3", "0x1003_2.pag"),
            _var("Variant 3", "device3_371_1", "device3_371_2", "device3_371_3", "0x1003_3.pag"),
            _var("Variant 4", "device4_371_1", "device4_371_2", "device4_371_3", "0x1003_4.pag"),
        ],
        features=_feat(space_audio=True, dual_device=True, dual_device_info=True, find_ear=True, edit_name=True, tone_volume=True, adaptive_volume=True, game_mode=True),
        aliases=["OpenSnap Air", "OPN371"],
    ),
    _entry(
        3710, [4102], "oraimo OpenSnap HAYATO", "JL", "OPN371_FF", "half_in_ear",
        [_var("Default", "device_371_ff", "device_371_2", "device_371_3", "0x1006.pag")],
        features=_feat(space_audio=True, tone_volume=True, game_mode=True, dual_device_info=True, adaptive_volume=True, edit_name=True, find_ear=True, default_havybass=True, middle_east_eq=True),
        eq_style="balance_opn",
        aliases=["OpenSnap HAYATO"],
    ),
    _entry(
        372, [38], "oraimo OpenSnap N", "BT", "372", "open",
        [_var("Black", "ic_device_372_black_close", "ic_ear_control_372_black_left", "ic_ear_control_372_black_right", "0x0026.pag")],
        features=_feat(dual_device=True, game_mode=True),
        aliases=["OpenSnap N"],
    ),
    _entry(
        373, [48], "oraimo OpenSnap", "BT", "373", "open",
        [
            _var("Variant 1", "device1_373_1", "device1_373_2", "device1_373_3", "0x0030_1.pag"),
            _var("Variant 2", "device2_373_1", "device2_373_2", "device2_373_3", "0x0030_2.pag"),
        ],
        features=_feat(dual_device=True, game_mode=True),
        aliases=["OpenSnap"],
    ),
    _entry(
        374, [4100], "oraimo OpenSnap N2", "JL", "OPN374", "open",
        [
            _var("Variant 1", "device_374_1",  "device_374_1",  "device_374_1",  "0x1004_1.pag"),
            _var("Variant 2", "device2_374_1", "device2_374_2", "device2_374_3", "0x1004_2.pag"),
            _var("Variant 3", "device3_374_1", "device3_374_2", "device3_374_3", "0x1004_3.pag"),
        ],
        features=_feat(space_audio=True, dual_device=True, find_ear=True, adaptive_volume=True, game_mode=True),
        aliases=["OpenSnap N2", "OPN374"],
    ),
    _entry(
        375, [4103], "oraimo OpenArc Air", "JL", "OPN375", "open",
        [
            _var("Variant 1", "device1_375_1", "device1_375_2", "device1_375_3", "0x1007_1.pag"),
            _var("Variant 2", "device2_375_1", "device2_375_2", "device2_375_3", "0x1007_2.pag"),
        ],
        features=_feat(space_audio=True, tone_volume=True, game_mode=True, dual_device_info=True, adaptive_volume=True, edit_name=True, find_ear=True, default_havybass=True, middle_east_eq=True),
        eq_style="balance_opn",
        aliases=["OpenArc Air", "OPN375"],
    ),
    _entry(
        377, [4104], "oraimo OpenSnap N3", "JL", "OPN377N", "half_in_ear",
        [_var("Default", "device_371_1", "device_371_2", "device_371_3", "")],
        features=_feat(space_audio=True, tone_volume=True, adaptive_volume=True, game_mode=True, dual_device_info=True, edit_name=True, find_ear=True, default_havybass=True),
        aliases=["OpenSnap N3", "OPN377N"],
    ),
    _entry(
        662, [4096], "oraimo OpenCirclet 2", "BT", "OPN662", "open",
        [_var("Black", "ic_device_662_black", "ic_device_662_black", "ic_device_662_black", "0x1000.pag")],
        features=_feat(dual_device=True, game_mode=True, ear_control=False),
        aliases=["OpenCirclet 2", "OPN662"],
    ),
    _entry(
        666, [4097], "oraimo OpenArc", "BT", "OPN666", "open",
        [_var("Black", "ic_device_666_black_close", "ic_ear_control_666_black_left", "ic_ear_control_666_black_right", "0x1001.pag")],
        features=_feat(dual_device=True, game_mode=True),
        aliases=["OpenArc", "OPN666"],
    ),
    _entry(
        671, [4101], "oraimo OpenSnap 2", "JL", "OPN671", "half_in_ear",
        [
            _var("Variant 1", "device_671_1",  "device_671_2",  "device_671_3",  "0x1005_1.pag"),
            _var("Variant 2", "device2_671_1", "device2_671_2", "device2_671_3", "0x1005_2.pag"),
        ],
        features=_feat(space_audio=True, dual_device=True, dual_device_info=True, find_ear=True, edit_name=True, tone_volume=True, adaptive_volume=True, middle_east_eq=True, key_setting=True, game_mode=True),
        eq_style="balance",
        aliases=["OpenSnap 2", "OPN671"],
    ),
    _entry(
        675, [4098], "oraimo SpaceArc", "BT", "OPN675", "open",
        [_var("Black", "ic_device_675_black_close", "ic_ear_control_675_black_left", "ic_ear_control_675_black_right", "0x1002.pag")],
        features=_feat(dual_device=True, game_mode=True, hidden_eq="105d"),
        aliases=["SpaceArc", "OPN675"],
    ),

    # --- Neckbands & Over-Ear Headphones ---
    _entry(
        310, [8198], "oraimo Necklace Neo", "BT", "310", "headset",
        [_var(f"Color {i}", f"device{'' if i == 1 else i}_310", f"device{'' if i == 1 else i}_310", f"device{'' if i == 1 else i}_310", f"0x2006_{i}.pag") for i in range(1, 5)],
        features=_feat(dual_device=True, edit_name=True, game_mode=True, ear_control=False),
        aliases=["Necklace Neo"],
    ),
    _entry(
        311, [8195], "oraimo Necklace Lite", "JL", "311", "headset",
        [
            _var("Gray",  "ic_device_311_gray",  "ic_device_311_gray",  "ic_device_311_gray",  "0x2003_1.pag"),
            _var("Green", "ic_device_311_green", "ic_device_311_green", "ic_device_311_green", "0x2003_2.pag"),
        ],
        features=_feat(game_mode=True, ear_control=False),
        aliases=["Necklace Lite"],
    ),
    _entry(
        611, [8196], "oraimo Necklace 5", "JL", "611", "headset",
        [_var("Default", "device_611", "device_611", "device_611", "0x2004.pag")],
        features=_feat(anc=True, dual_device=True, game_mode=True, ear_control=False),
        aliases=["Necklace 5"],
    ),
    _entry(
        6111, [8197], "oraimo Necklace 5", "JL", "611_MJL", "headset",
        [_var("Tahsan Edition", "device_611_mjl", "device_611_mjl", "device_611_mjl", "0x2005.pag")],
        features=_feat(anc=True, dual_device=True, game_mode=True, ear_control=False, hidden_eq="tahsan"),
        aliases=["Necklace 5 (Tahsan)"],
    ),
    _entry(
        316, [12294], "oraimo BoomPop Air+", "JL", "316", "headset",
        [_var(f"Color {i}", f"device{'' if i == 1 else i}_316", f"device{'' if i == 1 else i}_316", f"device{'' if i == 1 else i}_316", f"0x3006_{i}.pag") for i in range(1, 6)],
        features=_feat(dual_device=True, dual_device_info=True, edit_name=True, tone_volume=True, game_mode=True, ear_control=False),
        aliases=["BoomPop Air+"],
    ),
    _entry(
        317, [12291], "oraimo BoomPop Lite", "JL", "317", "headset",
        [
            _var("Black", "ic_device_317_black", "ic_device_317_black", "ic_device_317_black", "0x3003_1.pag"),
            _var("Gray",  "ic_device_317_gray",  "ic_device_317_gray",  "ic_device_317_gray",  "0x3003_2.pag"),
            _var("Gold",  "ic_device_317_gold",  "ic_device_317_gold",  "ic_device_317_gold",  "0x3003_3.pag"),
        ],
        features=_feat(dual_device=True, game_mode=True, ear_control=False),
        aliases=["BoomPop Lite"],
    ),
    _entry(
        610, [12288], "oraimo BoomPop2", "JL", "610", "headset",
        [_var("Default", "ic_device_610", "ic_device_610", "ic_device_610", "0x3000.pag")],
        features=_feat(game_mode=True, ear_control=False),
        aliases=["BoomPop2"],
    ),
    _entry(
        6100, [12289], "oraimo BoomPop2S", "JL", "610S", "headset",
        [_var("Default", "ic_device_610s", "ic_device_610s", "ic_device_610s", "0x3001.pag")],
        features=_feat(game_mode=True, ear_control=False),
        aliases=["BoomPop2S"],
    ),
    _entry(
        617, [12297], "oraimo BoomPop 3", "BT", "617", "headset",
        [_var("Default", "ic_device_610", "ic_device_610", "ic_device_610", "0x3009.pag")],
        features=_feat(anc=True, space_audio=True, game_mode=True, dual_device_info=True, edit_name=True, tone_volume=True, default_havybass=True, middle_east_eq=True, ear_control=False),
        eq_style="balance_opn",
        aliases=["BoomPop 3"],
    ),
    _entry(
        670, [12295], "oraimo OpenLoop", "BT", "670", "headset",
        [_var("Default", "device_670", "device_670", "device_670", "0x3007.pag")],
        features=_feat(dual_device=True, dual_device_info=True, edit_name=True, tone_volume=True, adaptive_volume=True, game_mode=True, ear_control=False),
        aliases=["OpenLoop"],
    ),
    _entry(
        915, [12293], "oraimo BoomPop N", "BT", "915", "headset",
        [_var("Black", "ic_device_915_black", "ic_device_915_black", "ic_device_915_black", "0x3005.pag")],
        features=_feat(dual_device=True, dual_device_info=True, edit_name=True, game_mode=True, ear_control=False),
        aliases=["BoomPop N"],
    ),
    _entry(
        917, [12292, 12296], "oraimo BoomPop Pro", "JL", "917", "headset",
        [
            _var("Black", "ic_device_917_black", "ic_device_917_black", "ic_device_917_black", "0x3004_1.pag"),
            _var("White", "ic_device_917_white", "ic_device_917_white", "ic_device_917_white", "0x3004_2.pag"),
        ],
        features=_feat(anc=True, dual_device=True, game_mode=True, ear_control=False),
        aliases=["BoomPop Pro"],
    ),

    # --- Speakers / Soundbars ---
    _entry(
        300, [16384], "oraimo SpaceBox", "JL", "300", "speaker",
        [_var("Gray", "ic_device_300_gray", "ic_device_300_gray", "ic_device_300_gray", "0x4000.pag")],
        features=_feat(speaker=True, game_mode=False, ear_control=False),
        eq_style="speaker",
        aliases=["SpaceBox"],
    ),
    _entry(
        3001, [16387], "oraimo SpaceBox", "JL", "300_MJL", "speaker",
        [_var("Gray", "ic_device_300_mjl_gray", "ic_device_300_mjl_gray", "ic_device_300_mjl_gray", "0x4003.pag")],
        features=_feat(speaker=True, game_mode=False, ear_control=False, hidden_eq="tahsan"),
        eq_style="speaker",
    ),
    _entry(
        3002, [16388], "oraimo SpaceBox", "JL", "300_YN", "speaker",
        [_var("Gray", "ic_device_300_gray", "ic_device_300_gray", "ic_device_300_gray", "0x4004.pag")],
        features=_feat(speaker=True, game_mode=False, ear_control=False),
        eq_style="speaker",
    ),
    _entry(
        3003, [16389], "oraimo SpaceBox", "JL", "300_AJ", "speaker",
        [_var("Gray", "ic_device_300_gray", "ic_device_300_gray", "ic_device_300_gray", "0x4005.pag")],
        features=_feat(speaker=True, game_mode=False, ear_control=False),
        eq_style="speaker",
    ),
    _entry(
        680, [16391, 16392], "oraimo SpaceBox Active", "JL", "680", "speaker",
        [
            _var("Variant 1", "device_680",  "device_680",  "device_680",  "0x4007_1.pag"),
            _var("Variant 2", "device2_680", "device2_680", "device2_680", "0x4007_2.pag"),
        ],
        features=_feat(speaker=True, game_mode=False, ear_control=False),
        eq_style="speaker",
        aliases=["SpaceBox Active"],
    ),
    _entry(
        682, [16386], "oraimo SpaceBox Pro", "BT", "682", "speaker",
        [_var("Gray", "ic_device_682_gray", "ic_device_682_gray", "ic_device_682_gray", "0x4002.pag")],
        features=_feat(speaker=True, game_mode=False, ear_control=False),
        eq_style="speaker",
        aliases=["SpaceBox Pro"],
    ),
    _entry(
        687, [16400], "oraimo HomeBox", "BT", "687", "speaker",
        [_var("Default", "device_687", "device_687", "device_687", "")],
        features=_feat(speaker=True, game_mode=False, ear_control=False),
        eq_style="speaker",
        aliases=["HomeBox"],
    ),
    _entry(
        982, [16390], "oraimo SpaceBox Max", "BT", "982", "speaker",
        [_var("Default", "device_982", "device_982", "device_982", "0x4006.pag")],
        features=_feat(speaker=True, game_mode=False, ear_control=False),
        eq_style="speaker",
        aliases=["SpaceBox Max"],
    ),
]

_BY_PRODUCT_ID: dict[int, dict[str, Any]] = {}
_BY_DEVICE_TYPE: dict[int, dict[str, Any]] = {}
_BY_NAME_LOWER: dict[str, dict[str, Any]] = {}

for _item in PRODUCTS:
    _BY_DEVICE_TYPE[_item["device_type"]] = _item
    for _pid in _item["product_ids"]:
        _BY_PRODUCT_ID[_pid] = _item
    _BY_NAME_LOWER[_item["name"].lower()] = _item
    for _alias in _item["aliases"]:
        _BY_NAME_LOWER[_alias.lower()] = _item


def get_presets_for_product(entry: dict[str, Any]) -> list[dict[str, Any]]:
    style = entry.get("eq_style", "standard")
    if style == "speaker":
        return list(PRESETS_SPEAKER)
    if style == "balance_opn":
        return list(PRESETS_OPN_HEADSET) + [PRESET_BALANCE]
    if style == "balance":
        return list(PRESETS_STANDARD) + [PRESET_BALANCE]
    return list(PRESETS_STANDARD)


def by_product_id(pid: int) -> dict[str, Any] | None:
    return _BY_PRODUCT_ID.get(int(pid))


def by_device_type(device_type: int) -> dict[str, Any] | None:
    return _BY_DEVICE_TYPE.get(int(device_type))


def by_name(name: str) -> dict[str, Any] | None:
    if not name:
        return None
    low = name.strip().lower()
    if low in _BY_NAME_LOWER:
        return _BY_NAME_LOWER[low]
    # Substring fallback matching longest known model name first
    for k in sorted(_BY_NAME_LOWER.keys(), key=len, reverse=True):
        if k in low:
            return _BY_NAME_LOWER[k]
    return None


def resolve_device(
    *,
    product_id: int | None = None,
    device_type: int | None = None,
    name: str | None = None,
    default_device_type: int = 3231,
) -> dict[str, Any]:
    """Resolve the best matching catalog entry, defaulting to SpaceBuds Neo+ (3231)."""
    entry = None
    if product_id is not None and int(product_id) in _BY_PRODUCT_ID:
        entry = _BY_PRODUCT_ID[int(product_id)]
    elif device_type is not None and int(device_type) in _BY_DEVICE_TYPE:
        entry = _BY_DEVICE_TYPE[int(device_type)]
    elif name:
        entry = by_name(name)
    if entry is None:
        entry = _BY_DEVICE_TYPE[default_device_type]
    out = dict(entry)
    out["presets"] = get_presets_for_product(entry)
    out["hidden_preset"] = TAHSAN_HIDDEN_PRESET if entry["features"].get("hidden_eq") else None
    out["eq_freqs"] = list(EQ_FREQS)
    return out


def list_products() -> list[dict[str, Any]]:
    return [
        {
            "device_type": p["device_type"],
            "product_id": p["product_id"],
            "name": p["name"],
            "chip": p["chip"],
            "ota_tn": p["ota_tn"],
            "form_factor": p["form_factor"],
            "variants_count": len(p["variants"]),
            "thumb": p["variants"][0]["case_img"] if p["variants"] else "",
            "features": p["features"],
        }
        for p in PRODUCTS
    ]


@dataclass
class BleBeaconInfo:
    company_id: int
    version: int
    product_id: int
    device_type: int
    classic_mac: str
    color_index: int
    use_custom_spp_uuid: bool
    need_auth: bool
    connection_state: int
    raw_hex: str


def decode_ble_beacon(manufacturer_data: dict[int, bytes]) -> BleBeaconInfo | None:
    """
    Decode oraimo / Bluetrum BLE manufacturer advertising payload (`0x0942` / `0x0301` / `0x4301`).

    Exact match to `com.bluetrum.devicemanager.models.DeviceBeacon` / `DeviceBeaconV2` / `DeviceBeaconV4`:
    - `version = payload[0] & 0x0F` (length 8 or 13 treats version as 1)
    - `product_id` = `uint16_le(payload[1:3])`
    - `V2` / `V3` / `V4`: bytes[3:9] XOR `0xAD` -> classic BT MAC
    - `V2` / `V4` byte[9] (when present & product allows): color index / status
    """
    for cid in OR_BLE_COMPANY_IDS:
        payload = manufacturer_data.get(cid)
        if not payload or len(payload) < 8:
            continue
        plen = len(payload)
        ver = 1 if plen in (8, 13) else (payload[0] & 0x0F)
        if ver not in (1, 2):
            continue

        pid = int.from_bytes(payload[1:3], "little")
        # V2, V3 (len=8), and V4 (len in 9,10,13,27 & ver=1) all XOR MAC with 0xAD (-83)
        mac_bytes = [b ^ 0xAD for b in payload[3:9]]
        mac_str = ":".join(f"{b:02X}" for b in mac_bytes)

        raw_flags = payload[9] if plen > 9 else 0
        use_custom_spp = bool((raw_flags >> 4) & 1) if ver == 2 else False
        need_auth = bool(raw_flags & 1) if plen > 9 else False
        conn_state = (raw_flags >> 2) & 0x03 if plen > 9 else 0

        raw_color = payload[9] if plen > 9 else 0
        if pid in _DATA9_MINUS1_PRODUCT_IDS:
            color_index = max(raw_color - 1, 0)
        elif pid in _DATA9_PRODUCT_IDS:
            color_index = raw_color
        else:
            color_index = 0
        entry = by_product_id(pid)
        return BleBeaconInfo(
            company_id=cid,
            version=ver,
            product_id=pid,
            device_type=entry["device_type"] if entry else -1,
            classic_mac=mac_str,
            color_index=color_index,
            use_custom_spp_uuid=use_custom_spp,
            need_auth=need_auth,
            connection_state=conn_state,
            raw_hex=payload.hex(" "),
        )
    return None

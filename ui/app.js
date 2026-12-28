const $ = (id) => document.getElementById(id);

/* Icon sets live in icons.js (with icons-fallback.js loaded before it).
 * A missing or half-broken icon must never throw out of a render or init step. */
const ICON_FALLBACK_SVG =
  '<svg class="svg-ico svg-fallback" viewBox="0 0 24 24" aria-hidden="true">' +
  '<circle cx="12" cy="12" r="3" fill="currentColor"/></svg>';

function icon(name, ...args) {
  try {
    const lib = window.Icons;
    const fn = lib && lib[name];
    if (typeof fn === "function") {
      const svg = fn(...args);
      if (typeof svg === "string" && svg) return svg;
    }
  } catch (err) {
    console.warn(`[oraimo] icon ${String(name)} failed`, err);
  }
  return ICON_FALLBACK_SVG;
}

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (ch) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  }[ch]));
}

const els = {
  topbar: $("topbar"),
  dot: $("connDot"),
  glow: $("glow"),
  topTitle: $("topTitle"),
  back: $("backBtn"),
  saveEq: $("saveEq"),
  saveLang: $("saveLang"),
  bottomNav: $("bottomNav"),
  navDevice: $("navDevice"),
  navMe: $("navMe"),
  screens: {
    devices: $("screen-devices"),
    me: $("screen-me"),
    "my-devices": $("screen-my-devices"),
    search: $("screen-search"),
    language: $("screen-language"),
    about: $("screen-about"),
    statement: $("screen-statement"),
    home: $("screen-home"),
    eq: $("screen-eq"),
    edit: $("screen-edit"),
    keys: $("screen-keys"),
    firmware: $("screen-firmware"),
    product: $("screen-product"),
    device: $("screen-device"),
    settings: $("screen-settings"),
    themes: $("screen-themes"),
    profiles: $("screen-profiles"),
    hooks: $("screen-hooks"),
    dev: $("screen-dev"),
  },
  devicesTabList: $("devicesTabList"),
  devicesStatus: $("devicesStatus"),
  addDeviceBtn: $("addDeviceBtn"),
  meMyDevices: $("meMyDevices"),
  meForcedUpgrade: $("meForcedUpgrade"),
  meLanguage: $("meLanguage"),
  meProfiles: $("meProfiles"),
  meHooks: $("meHooks"),
  meThemes: $("meThemes"),
  meSettings: $("meSettings"),
  meDev: $("meDev"),
  meAbout: $("meAbout"),
  meStatement: $("meStatement"),
  myDevicesList: $("myDevicesList"),
  myDevicesStatus: $("myDevicesStatus"),
  searchSpinner: $("searchSpinner"),
  searchStatus: $("searchStatus"),
  searchResults: $("searchResults"),
  reSearchBtn: $("reSearchBtn"),
  langList: $("langList"),
  stmtTerms: $("stmtTerms"),
  stmtPrivacy: $("stmtPrivacy"),
  stmtWithdraw: $("stmtWithdraw"),
  battLeft: $("battLeft"),
  battRight: $("battRight"),
  battCase: $("battCase"),
  cellLeft: $("cellLeft"),
  cellRight: $("cellRight"),
  cellCase: $("cellCase"),
  earLeftIcon: $("earLeftIcon"),
  earRightIcon: $("earRightIcon"),
  earCaseIcon: $("earCaseIcon"),
  bleLeft: $("bleLeft"),
  bleRight: $("bleRight"),
  lvlLeft: $("lvlLeft"),
  lvlRight: $("lvlRight"),
  lvlCase: $("lvlCase"),
  modes: [...document.querySelectorAll(".mode")],
  label: $("modeLabel"),
  game: $("gameSwitch"),
  spaceSwitch: $("spaceSwitch"),
  status: $("status"),
  fwValue: $("fwValue"),
  fwDot: $("fwDot"),
  fwCurrent: $("fwCurrent"),
  fwLoading: $("fwLoading"),
  fwNoUpdate: $("fwNoUpdate"),
  fwCloudNote: $("fwCloudNote"),
  fwSafetyNote: $("fwSafetyNote"),
  fwUpgradeCard: $("fwUpgradeCard"),
  fwNewVer: $("fwNewVer"),
  fwReleaseNotes: $("fwReleaseNotes"),
  fwProgressBox: $("fwProgressBox"),
  fwProgressFill: $("fwProgressFill"),
  fwProgressMsg: $("fwProgressMsg"),
  fwAuditRow: $("fwAuditRow"),
  fwAuditBadge: $("fwAuditBadge"),
  fwAuditDownloadBtn: $("fwAuditDownloadBtn"),
  fwUpgradeBtn: $("fwUpgradeBtn"),
  fwCancelBtn: $("fwCancelBtn"),
  fwRefreshBtn: $("fwRefreshBtn"),
  fwConfirmSheet: $("fwConfirmSheet"),
  fwAckCheck: $("fwAckCheck"),
  closeFwUpgrade: $("closeFwUpgrade"),
  cancelFwUpgrade: $("cancelFwUpgrade"),
  confirmFwUpgrade: $("confirmFwUpgrade"),
  confirmFwUpgradeAudit: $("confirmFwUpgradeAudit"),
  aboutVersion: $("aboutVersion"),
  aboutCompat: $("aboutCompat"),
  resetEqBtn: $("resetEqBtn"),
  sheet: $("sheet"),
  closeSheet: $("closeSheet"),
  reconnect: $("reconnect"),
  factStatus: $("factStatus"),
  factPort: $("factPort"),
  factError: $("factError"),
  ancCard: $("ancCard"),
  spaceRow: $("spaceRow"),
  keysCard: $("keysCard"),
  gameRow: $("gameRow"),
  dualRow: $("dualRow"),
  dualSwitch: $("dualSwitch"),
  findRow: $("findRow"),
  findState: $("findState"),
  renameRow: $("renameRow"),
  btNameValue: $("btNameValue"),
  toEq: $("toEq"),
  toKeys: $("toKeys"),
  toFirmware: $("toFirmware"),
  toGuide: $("toGuide"),
  toDevice: $("toDevice"),
  headset: $("headset"),
  heroCase: $("heroCase"),
  heroPag: $("heroPag"),
  heroCaseImg: $("heroCaseImg"),
  heroBudLeft: $("heroBudLeft"),
  heroBudRight: $("heroBudRight"),
  fwHeadset: $("fwHeadset"),
  productPager: $("productPager"),
  productTrack: $("productTrack"),
  productPrev: $("productPrev"),
  productNext: $("productNext"),
  productPhoto: $("productPhoto"),
  productDots: $("productDots"),
  eqHiddenSection: $("eqHiddenSection"),
  exclusiveSection: $("eqExclusiveSection"),
  exclusiveBanner: $("exclusiveBanner"),
  exclusiveBadge: $("exclusiveBadge"),
  exclusiveGrid: $("eqExclusiveGrid"),
  unbind: $("unbind"),
  unbindSheet: $("unbindSheet"),
  cancelUnbind: $("cancelUnbind"),
  confirmUnbind: $("confirmUnbind"),
  withdrawSheet: $("withdrawSheet"),
  cancelWithdraw: $("cancelWithdraw"),
  confirmWithdraw: $("confirmWithdraw"),
  legalSheet: $("legalSheet"),
  legalTitle: $("legalTitle"),
  legalBody: $("legalBody"),
  closeLegal: $("closeLegal"),
  eqChart: $("eqChart"),
  eqGrid: $("eqGrid"),
  premiumBanner: $("premiumBanner"),
  premiumTitle: $("premiumTitle"),
  premiumBadge: $("premiumBadge"),
  eqStatus: $("eqStatus"),
  editChart: $("editChart"),
  editSliders: $("editSliders"),
  editStatus: $("editStatus"),
  earImage: $("earImage"),
  tabLeft: $("tabLeft"),
  tabRight: $("tabRight"),
  keyPicker: $("keyPicker"),
  keyMode: $("keyMode"),
  keyRows: $("keyRows"),
  keyStatus: $("keyStatus"),
  deviceName: $("deviceName"),
  deviceRows: $("deviceRows"),
  deviceStatus: $("deviceStatus"),
  actionSheet: $("actionSheet"),
  actionTitle: $("actionTitle"),
  actionList: $("actionList"),
  deleteSheet: $("deleteSheet"),
  deleteText: $("deleteText"),
  confirmDelete: $("confirmDelete"),
  cancelDelete: $("cancelDelete"),
};

const LABEL = {
  0: "Noise Cancellation Off",
  1: "Noise Cancellation",
  2: "Transparency",
};

const DEFAULT_PRODUCT = {
  device_type: 3231,
  product_id: 37,
  name: "oraimo SpaceBuds Neo+",
  chip: "JL",
  ota_tn: "323P",
  form_factor: "in_ear",
  variants: [
    {
      name: "Obsidian Black",
      case_img: "assets/products/ic_device_323p_black_close.png",
      left_img: "assets/products/ic_ear_control_323p_black_left.png",
      right_img: "assets/products/ic_ear_control_323p_black_right.png",
      pag: "0x0025_1.pag",
    },
    {
      name: "Space White",
      case_img: "assets/products/ic_device_323p_white_close.png",
      left_img: "assets/products/ic_ear_control_323p_white_left.png",
      right_img: "assets/products/ic_ear_control_323p_white_right.png",
      pag: "0x0025_2.pag",
    },
  ],
  features: {
    anc: true,
    game_mode: true,
    space_audio: true,
    ear_control: true,
    dual_device: false,
    find_ear: false,
    edit_name: false,
    hidden_eq: "tahsan",
  },
};

const DEFAULT_IMAGE = DEFAULT_PRODUCT.variants[0].case_img;

const X_LABELS = ["50", "100", "400", "1k", "2.5k", "6.3k", "16k"];

const PRESET_ICONS = {
  standard: "standard",
  "havybass™": "bass",
  rock: "rock",
  jazz: "jazz",
  vocal: "vocal",
  custom: "custom",
  movie: "rock",
  music: "jazz",
  news: "vocal",
  sport: "bass",
  night: "standard",
  // "custom" is the Create (+) glyph; keep Game on a slider icon.
  game: "rock",
};

const GESTURE_ICONS = {
  1: {
    1: "assets/ic_ear_control_left_1.png",
    2: "assets/ic_ear_control_left_2.png",
    3: "assets/ic_ear_control_left_3.png",
  },
  2: {
    1: "assets/ic_ear_control_right_1.png",
    2: "assets/ic_ear_control_right_2.png",
    3: "assets/ic_ear_control_right_3.png",
  },
};

const GESTURE_SIZES = {
  1: { 1: [27.5, 34.5], 2: [30.5, 38.5], 3: [30.5, 40] },
  2: { 1: [27.5, 35], 2: [30.5, 37.5], 3: [30.5, 39.5] },
};

const GESTURE_TITLES = {
  1: {
    1: "Tap left earbud",
    2: "Double-tap left earbud",
    3: "Triple-tap left earbud",
  },
  2: {
    1: "Tap right earbud",
    2: "Double-tap right earbud",
    3: "Triple-tap right earbud",
  },
};

const LANGUAGES = [
  { code: "zh", label: "简体中文" },
  { code: "en", label: "English" },
  { code: "fr", label: "Français" },
  { code: "ar", label: "امارات عربية متحدة" },
  { code: "nl", label: "Nederlands" },
  { code: "pl", label: "Polski" },
  { code: "es", label: "Español" },
  { code: "hu", label: "Magyar" },
  { code: "de", label: "Deutsch" },
  { code: "tr", label: "Türkçe" },
  { code: "it", label: "Italiano" },
  { code: "pt", label: "Português" },
  { code: "th", label: "ไทย" },
];

const I18N = {
  en: {
    nav_device: "Device",
    nav_me: "Me",
    my_device: "My Device(s)",
    add_device: "Add Device",
    settings: "Settings",
    forced_upgrade: "Forced upgrade",
    language: "Language",
    about: "About oraimo sound",
    statement: "Statement",
    noise_control_mode: "Noise Control Mode",
    sound_control: "Sound Control",
    equalizer: "Equalizer",
    spatial_sound: "Sound360 Spatial Audio",
    earbud_control: "Earbud Control",
    earbud_touch_control: "Earbud Touch Control",
    more: "More",
    game_mode: "Game Mode",
    firmware_update: "Firmware Update",
    quick_start_guide: "Quick Start Guide",
    device_info: "Device Info",
    unbind_device: "Unbind the Device",
  },
  fr: {
    nav_device: "Appareil",
    nav_me: "Moi",
    my_device: "Mes appareils",
    add_device: "Ajouter un appareil",
    settings: "Paramètres",
    forced_upgrade: "Mise à niveau forcée",
    language: "Langue",
    about: "À propos d'oraimo sound",
    statement: "Déclaration",
    noise_control_mode: "Mode de contrôle du bruit",
    sound_control: "Contrôle du son",
    equalizer: "Égaliseur",
    spatial_sound: "Audio spatial Sound360",
    earbud_control: "Contrôle des écouteurs",
    earbud_touch_control: "Contrôle tactile",
    more: "Plus",
    game_mode: "Mode Jeu",
    firmware_update: "Mise à jour du micrologiciel",
    quick_start_guide: "Guide de démarrage rapide",
    device_info: "Infos de l'appareil",
    unbind_device: "Dissocier l'appareil",
  },
  de: {
    nav_device: "Gerät",
    nav_me: "Ich",
    my_device: "Meine Geräte",
    add_device: "Gerät hinzufügen",
    settings: "Einstellungen",
    forced_upgrade: "Erzwungenes Upgrade",
    language: "Sprache",
    about: "Über oraimo sound",
    statement: "Erklärung",
    noise_control_mode: "Geräuschkontrollmodus",
    sound_control: "Klangsteuerung",
    equalizer: "Equalizer",
    spatial_sound: "Sound360 Raumklang",
    earbud_control: "Ohrhörer-Steuerung",
    earbud_touch_control: "Touch-Steuerung",
    more: "Mehr",
    game_mode: "Spielmodus",
    firmware_update: "Firmware-Update",
    quick_start_guide: "Schnellstartanleitung",
    device_info: "Geräteinfo",
    unbind_device: "Gerät entkoppeln",
  },
  es: {
    nav_device: "Dispositivo",
    nav_me: "Yo",
    my_device: "Mis dispositivos",
    add_device: "Añadir dispositivo",
    settings: "Ajustes",
    forced_upgrade: "Actualización forzada",
    language: "Idioma",
    about: "Acerca de oraimo sound",
    statement: "Declaración",
    noise_control_mode: "Modo de control de ruido",
    sound_control: "Control de sonido",
    equalizer: "Ecualizador",
    spatial_sound: "Audio espacial Sound360",
    earbud_control: "Control de auriculares",
    earbud_touch_control: "Control táctil",
    more: "Más",
    game_mode: "Modo juego",
    firmware_update: "Actualización de firmware",
    quick_start_guide: "Guía de inicio rápido",
    device_info: "Info del dispositivo",
    unbind_device: "Desvincular dispositivo",
  },
  ar: {
    nav_device: "الجهاز",
    nav_me: "أنا",
    my_device: "أجهزتي",
    add_device: "إضافة جهاز",
    settings: "الإعدادات",
    forced_upgrade: "ترقية إجبارية",
    language: "اللغة",
    about: "حول oraimo sound",
    statement: "البيان",
    noise_control_mode: "وضع التحكم في الضوضاء",
    sound_control: "التحكم في الصوت",
    equalizer: "المعادل",
    spatial_sound: "صوت Sound360 المكاني",
    earbud_control: "التحكم بالسماعة",
    earbud_touch_control: "التحكم باللمس",
    more: "المزيد",
    game_mode: "وضع الألعاب",
    firmware_update: "تحديث البرنامج الثابت",
    quick_start_guide: "دليل البدء السريع",
    device_info: "معلومات الجهاز",
    unbind_device: "إلغاء ربط الجهاز",
  },
};

const TITLES = {
  devices: "oraimo sound",
  me: "",
  "my-devices": "My Device(s)",
  search: "Search and Pair",
  language: "Language",
  about: "About oraimo sound",
  statement: "Statement",
  home: "",
  eq: "Equalizer",
  edit: "Edit Equalizer",
  keys: "Earbud Touch Control",
  firmware: "Firmware Update",
  product: "Product Image",
  device: "Device Info",
  settings: "Desktop Settings",
  themes: "Themes & Community",
  profiles: "Smart Profiles",
  hooks: "Hooks & Events",
  dev: "Developer Mode",
};

const ROOT_TABS = new Set(["devices", "me"]);
const THUMB = 23;
const MAX_CUSTOM = 5;
const GUIDE_URL = "https://audio.oraimo.com/u/_announcement/349782d65131b3c894a82d96750127d5.pdf";

const state = {
  busy: false,
  polling: false,
  connected: false,
  port: null,
  btMac: "08:E4:DF:11:79:DA",
  battery: { left: null, right: null, case: null },
  anc: null,
  game: null,
  space: null,
  error: null,
  lastWrite: 0,
  screen: "devices",
  lastRoot: "devices",
  homeOrigin: "devices",
  fwOrigin: "home",
  eq: null,
  premium: null,
  exclusive: null,
  custom: [],
  keys: [],
  actions: {},
  keyModes: [],
  earModes: {},
  ear: 1,
  editing: [0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
  editSnapshot: null,
  editDirty: false,
  deleteIndex: null,
  fwLoaded: false,
  firmware: null,
  firmwareUpdate: false,
  fwCheck: null,
  eqMessage: null,
  product: DEFAULT_PRODUCT,
  colorIndex: Number(localStorage.getItem("spacebuds_color_index") || "0") || 0,
  finding: false,
  dualDevice: null,
  btName: null,
  savedLang: localStorage.getItem("spacebuds_lang") || "en",
  draftLang: localStorage.getItem("spacebuds_lang") || "en",
  unboundHidden: false,
};

let pollTimer = null;
let otaPollTimer = null;
let otaPollSeq = 0;
let previewTimer = null;
let previewChain = Promise.resolve();
let pendingEq = null;
let pagRuntimePromise = null;
let activePagView = null;
let activePagFile = null;
let currentPagKey = "";
const sliderEls = [];

/* ------------------------------------------------------------------ */
/* helpers                                                             */
/* ------------------------------------------------------------------ */

function setConn(on) {
  state.connected = Boolean(on);
  els.dot.dataset.state = on ? "on" : "off";
}

function setStatus(el, text, tone) {
  if (!el) return;
  el.textContent = text || "";
  if (tone) el.dataset.tone = tone;
  else delete el.dataset.tone;
}

function applyLanguage(code) {
  const dict = I18N[code] || I18N.en;
  document.documentElement.lang = code;
  document.documentElement.dir = code === "ar" ? "rtl" : "ltr";
  for (const node of document.querySelectorAll("[data-i18n]")) {
    const key = node.dataset.i18n;
    if (dict[key]) node.textContent = dict[key];
  }
}

function setBusy(on) {
  state.busy = on;
  document.body.dataset.busy = on ? "1" : "";
  for (const btn of els.modes) btn.disabled = on || !state.connected;
  els.game.disabled = on || !state.connected || state.game === null;
  els.spaceSwitch.disabled = on || !state.connected || state.space === null;
  els.saveEq.disabled = on;
  els.tabLeft.disabled = on;
  els.tabRight.disabled = on;
  els.keyPicker.disabled = on || !state.connected;
  for (const btn of els.eqGrid.querySelectorAll("button")) btn.disabled = on;
  if (els.exclusiveGrid) {
    for (const btn of els.exclusiveGrid.querySelectorAll("button")) btn.disabled = on;
  }
  if (els.premiumBanner) els.premiumBanner.disabled = on || !state.connected;
  for (const col of sliderEls) col.dataset.disabled = on ? "1" : "";
}

async function api(path, options = {}) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 15000);
  try {
    const res = await fetch(path, {
      cache: "no-store",
      signal: ctrl.signal,
      ...options,
      headers: options.body ? { "Content-Type": "application/json" } : undefined,
    });
    const data = await res.json().catch(() => ({}));
    if ("connected" in data) setConn(data.connected);
    if (!res.ok) {
      const err = new Error(data.error || `request failed (${res.status})`);
      err.payload = data;
      throw err;
    }
    return data;
  } catch (err) {
    if (err.name === "AbortError") {
      throw new Error("The control server did not answer within 15 seconds.");
    }
    throw err;
  } finally {
    clearTimeout(timer);
  }
}

function failure(err, el) {
  if (err.payload && "connected" in err.payload && !err.payload.connected) {
    setStatus(el, err.payload.error || String(err.message || err), "bad");
    return;
  }
  setStatus(el, String(err.message || err), "bad");
}

function friendlyError(raw) {
  if (!raw) return "The earbuds are not reachable.";
  if (/semaphore|could not open|access is denied|timed out|timeout/i.test(raw)) {
    return "Earbuds are off, asleep, or out of range. Open the case, then press Reconnect.";
  }
  return raw;
}

function hydrateIcons() {
  const map = {
    back: () => icon("back"),
    add: () => icon("add"),
    "right-arrow": () => icon("rightArrow"),
    "down-arrow": () => icon("downArrow"),
    "me-devices": () => icon("meIcon", "devices"),
    "me-language": () => icon("meIcon", "language"),
    "me-about": () => icon("meIcon", "about"),
    "me-statement": () => icon("meIcon", "statement"),
    "about-logo": () => icon("aboutLogo"),
    spinner: () => icon("spinner"),
    "noise-0": () => icon("noise", 0),
    "noise-1": () => icon("noise", 1),
    "noise-2": () => icon("noise", 2),
  };
  for (const el of document.querySelectorAll("[data-icon]")) {
    const fn = map[el.dataset.icon];
    if (!fn) continue;
    try {
      el.innerHTML = fn();
    } catch (err) {
      console.warn("[oraimo] icon hydration failed", el.dataset.icon, err);
      el.innerHTML = ICON_FALLBACK_SVG;
    }
  }
}

function setBatteryCell(cell, badge, lvl, ble, text, pct, name) {
  const present = state.connected && pct != null && pct > 0;
  if (name === "case" && !present) {
    cell.hidden = true;
    return;
  }
  cell.hidden = false;
  text.textContent = present ? `${pct}%` : "-";
  text.classList.toggle("absent", !present);
  if (present) {
    lvl.innerHTML = icon("battery", pct);
    lvl.hidden = false;
  } else {
    lvl.innerHTML = "";
    lvl.hidden = true;
  }
  badge.innerHTML = icon("earBadge", name, present, false);
  if (ble) ble.innerHTML = icon("ble", present, true);
}

/* ------------------------------------------------------------------ */
/* device list cards (Device tab + My Device(s))                       */
/* ------------------------------------------------------------------ */

function renderDeviceCards(container, allowDelete = false) {
  if (!container) return;
  const on = state.connected;
  const batt = state.battery || {};
  const mac = state.btMac || "08:E4:DF:11:79:DA";

  const leftChip = `
    <span class="dev-batt-chip ${on && batt.left != null ? "" : "off"}">
      ${icon("earBadge", "left", on && batt.left != null, true)}
      <span>${on && batt.left != null ? `${batt.left}%` : "-"}</span>
    </span>`;

  const rightChip = `
    <span class="dev-batt-chip ${on && batt.right != null ? "" : "off"}">
      ${icon("earBadge", "right", on && batt.right != null, true)}
      <span>${on && batt.right != null ? `${batt.right}%` : "-"}</span>
    </span>`;

  const caseChip = (!on || batt.case != null)
    ? `<span class="dev-batt-chip ${on && batt.case != null ? "" : "off"}">
         ${icon("earBadge", "case", on && batt.case != null, true)}
         <span>${on && batt.case != null ? `${batt.case}%` : "-"}</span>
       </span>`
    : "";

  const delBtn = allowDelete
    ? `<button class="dev-card-unbind" type="button" data-card-unbind="1" aria-label="Unbind device">
         ${icon("trash")}
       </button>`
    : "";

  const v = activeVariant();
  const prod = state.product || DEFAULT_PRODUCT;
  container.innerHTML = `
    <div class="dev-card-wrap">
      <button class="dev-card" type="button" data-open-device="1">
        <img class="dev-card-img blur-up" src="${esc(v.case_img)}" data-blur="loading" data-fallback="${esc(DEFAULT_IMAGE)}" alt="${esc(prod.name)}">
        <div class="dev-card-body">
          <div class="dev-card-name">${esc(prod.name)}</div>
          <div class="dev-card-mac">${esc(mac)}</div>
          <div class="dev-card-batts">${leftChip}${rightChip}${caseChip}</div>
        </div>
        <span class="dev-ble-icon">${icon("ble", on, false)}</span>
      </button>
      ${delBtn}
    </div>`;
}

function renderDevicesTab() {
  renderDeviceCards(els.devicesTabList, false);
  renderDeviceCards(els.myDevicesList, true);
  if (!state.connected && state.error) {
    const msg = /unbound/i.test(state.error)
      ? "Device unbound. Tap the device or Add Device to reconnect."
      : "";
    setStatus(els.devicesStatus, msg, null);
  } else {
    setStatus(els.devicesStatus, "", null);
  }
}

/* ------------------------------------------------------------------ */
/* router                                                              */
/* ------------------------------------------------------------------ */

function routeFromHash() {
  const h = location.hash.replace(/^#\/?/, "");
  return h in els.screens ? h : "devices";
}

function navigate(name) {
  if (name === "devices") {
    history.pushState(null, "", location.pathname + location.search);
    activate("devices");
    return;
  }
  if (location.hash === `#${name}`) {
    activate(name);
    return;
  }
  location.hash = name;
}

function productVariants() {
  const vars = state.product?.variants;
  return Array.isArray(vars) && vars.length ? vars : DEFAULT_PRODUCT.variants;
}

function activeVariant() {
  const vars = productVariants();
  const idx = state.colorIndex >= 0 && state.colorIndex < vars.length ? state.colorIndex : 0;
  return vars[idx];
}

function applyVariantAssets() {
  const vars = productVariants();
  const idx = state.colorIndex >= 0 && state.colorIndex < vars.length ? state.colorIndex : 0;
  state.colorIndex = idx;
  const v = vars[idx];
  const pname = state.product?.name || "oraimo Audio";
  if (els.heroCaseImg) {
    els.heroCaseImg.src = v.case_img;
    els.heroCaseImg.alt = pname;
  }
  if (els.heroBudLeft) els.heroBudLeft.src = v.left_img || v.case_img;
  if (els.heroBudRight) els.heroBudRight.src = v.right_img || v.case_img;
  if (els.fwHeadset) {
    els.fwHeadset.src = v.case_img;
    els.fwHeadset.alt = pname;
  }
  if (state.screen === "product") {
    syncProductPagerSelection();
  }
}

function buildProductPager() {
  if (!els.productTrack || !els.productDots) return;
  const vars = productVariants();
  const pname = state.product?.name || "oraimo Audio";
  els.productTrack.innerHTML = vars.map((v, i) => `
    <div class="product-slide" data-idx="${i}">
      <img class="product-photo blur-up" src="${esc(v.case_img)}" data-blur="loading" data-fallback="${esc(DEFAULT_IMAGE)}" alt="${esc(pname)}">
    </div>`).join("");
  if (vars.length > 1) {
    els.productDots.hidden = false;
    els.productDots.innerHTML = vars.map((v, i) => `
      <button class="product-dot" type="button" data-idx="${i}"
              aria-label="${esc(v.name || `Variant ${i + 1}`)}"
              aria-selected="${i === state.colorIndex}"></button>`).join("");
  } else {
    els.productDots.hidden = true;
    els.productDots.innerHTML = "";
  }
  syncProductPagerSelection(true);
}

function syncProductPagerSelection(instant = false) {
  if (!els.productTrack) return;
  const vars = productVariants();
  const idx = Math.max(0, Math.min(state.colorIndex, vars.length - 1));
  const w = els.productTrack.clientWidth;
  if (w > 0) {
    els.productTrack.scrollTo({ left: idx * w, behavior: instant ? "auto" : "smooth" });
  }
  for (const dot of els.productDots?.querySelectorAll(".product-dot") || []) {
    dot.setAttribute("aria-selected", String(Number(dot.dataset.idx) === idx));
  }
  const multi = vars.length > 1;
  if (els.productPrev) {
    els.productPrev.hidden = !multi;
    els.productPrev.disabled = idx <= 0;
    els.productPrev.title = idx > 0 ? (vars[idx - 1].name || "Previous") : "";
  }
  if (els.productNext) {
    els.productNext.hidden = !multi;
    els.productNext.disabled = idx >= vars.length - 1;
    els.productNext.title = idx < vars.length - 1 ? (vars[idx + 1].name || "Next") : "";
  }
}

async function setColorIndex(idx, persist = true) {
  const vars = productVariants();
  if (!vars.length) return;
  const clamped = Math.max(0, Math.min(Number(idx) || 0, vars.length - 1));
  state.colorIndex = clamped;
  localStorage.setItem("spacebuds_color_index", String(clamped));
  applyVariantAssets();
  renderDevicesTab();
  updateHeroAnimation(true);
  if (persist) {
    try {
      await api("/api/variant", {
        method: "POST",
        body: JSON.stringify({ color_index: clamped }),
      });
    } catch {
      /* local preference still applies */
    }
  }
}

function ensurePagRuntime() {
  if (!window.libpag?.PAGInit) return Promise.resolve(null);
  if (!pagRuntimePromise) {
    pagRuntimePromise = window.libpag
      .PAGInit({ locateFile: (file) => `vendor/${file}` })
      .catch(() => null);
  }
  return pagRuntimePromise;
}

async function renderPagHero(pagName, replay = false) {
  if (!els.heroCase || !els.heroPag || !pagName) return false;
  const PAG = await ensurePagRuntime();
  if (!PAG) return false;
  const key = `${pagName}`;
  try {
    if (key === currentPagKey && activePagView) {
      els.heroPag.hidden = false;
      els.heroCase.dataset.pag = "1";
      if (replay) {
        activePagView.setProgress(0);
        await activePagView.play();
      }
      return true;
    }
    const res = await fetch(`/api/pag/${encodeURIComponent(pagName)}`);
    if (!res.ok) return false;
    const buf = await res.arrayBuffer();
    const pagFile = await PAG.PAGFile.load(buf);
    if (!pagFile) return false;
    els.heroPag.hidden = false;
    if (activePagView && typeof activePagView.setComposition === "function") {
      try { activePagView.stop(); } catch {}
      if (activePagFile) {
        try { activePagFile.destroy(); } catch {}
      }
      activePagFile = pagFile;
      activePagView.setComposition(pagFile);
    } else {
      if (activePagView) {
        try { activePagView.destroy(); } catch {}
        activePagView = null;
      }
      if (activePagFile) {
        try { activePagFile.destroy(); } catch {}
      }
      const pagView = await PAG.PAGView.init(pagFile, els.heroPag);
      if (!pagView) {
        els.heroPag.hidden = true;
        return false;
      }
      activePagFile = pagFile;
      activePagView = pagView;
    }
    currentPagKey = key;
    activePagView.setRepeatCount(1);
    activePagView.setProgress(0);
    els.heroCase.dataset.pag = "1";
    await activePagView.play();
    return true;
  } catch {
    if (els.heroPag) els.heroPag.hidden = true;
    if (els.heroCase) delete els.heroCase.dataset.pag;
    return false;
  }
}

function updateHeroAnimation(replay = false) {
  if (!els.heroCase) return;
  applyVariantAssets();
  const v = activeVariant();
  if (v.pag && els.heroPag) {
    renderPagHero(v.pag, replay).then((ok) => {
      if (!ok && els.heroCase) {
        delete els.heroCase.dataset.pag;
        if (els.heroPag) els.heroPag.hidden = true;
      }
    });
  } else {
    delete els.heroCase.dataset.pag;
    if (els.heroPag) els.heroPag.hidden = true;
  }
  const batt = state.battery || {};
  const anyAwake = state.connected && (batt.left != null || batt.right != null || state.anc != null);
  if (replay) {
    els.heroCase.dataset.open = "0";
    void els.heroCase.offsetWidth;
  }
  if (anyAwake) {
    requestAnimationFrame(() => {
      if (els.heroCase) els.heroCase.dataset.open = "1";
    });
  } else {
    els.heroCase.dataset.open = "0";
  }
  if (els.heroBudLeft) {
    els.heroBudLeft.dataset.awake = batt.left == null && batt.right != null ? "0" : "1";
  }
  if (els.heroBudRight) {
    els.heroBudRight.dataset.awake = batt.right == null && batt.left != null ? "0" : "1";
  }
}

function activate(name) {
  if (!els.screens[name]) name = "devices";
  const prev = state.screen;
  if (prev === "edit" && name !== "edit" && state.editDirty && state.editSnapshot) {
    restoreEditSnapshot();
  }
  if (name === "home" && (prev === "devices" || prev === "my-devices" || prev === "search")) {
    state.homeOrigin = prev;
  }
  if (name === "firmware" && (prev === "me" || prev === "home")) {
    state.fwOrigin = prev;
  }
  if (ROOT_TABS.has(name)) state.lastRoot = name;

  state.screen = name;
  for (const [key, node] of Object.entries(els.screens)) node.hidden = key !== name;

  const isRoot = ROOT_TABS.has(name);
  els.bottomNav.hidden = !isRoot;
  document.body.classList.toggle("has-bottom-nav", isRoot);
  els.navDevice.setAttribute("aria-selected", String(name === "devices"));
  els.navMe.setAttribute("aria-selected", String(name === "me"));

  els.back.hidden = isRoot;
  els.topbar.classList.toggle("compact", name === "me");
  els.topTitle.textContent = TITLES[name] || "";
  els.saveEq.hidden = name !== "edit";
  els.saveLang.hidden = name !== "language";
  els.glow.hidden = name !== "home";
  window.scrollTo(0, 0);

  try {
    if (window.Studio && typeof window.Studio.onLeave === "function" && name !== "dev") {
      window.Studio.onLeave();
    }
    if (name === "devices" || name === "my-devices") {
      renderDevicesTab();
      refreshState();
    } else if (name === "home") {
      updateHeroAnimation(true);
      refreshState();
      loadDeviceLite();
    } else if (name === "product") {
      buildProductPager();
    } else if (name === "eq") {
      if (pendingEq) {
        const data = pendingEq;
        pendingEq = null;
        renderEq(data);
      } else {
        loadEq();
      }
    } else if (name === "edit") {
      renderEdit();
    } else if (name === "keys") {
      loadKeys();
    } else if (name === "firmware") {
      loadFirmware();
    } else if (name === "device") {
      loadDevice();
    } else if (name === "search") {
      runSearch();
    } else if (name === "language") {
      state.draftLang = state.savedLang;
      renderLanguages();
    } else if (window.Studio) {
      window.Studio.onEnter(name);
    }
  } catch (err) {
    console.error(`[oraimo] failed to enter screen: ${name}`, err);
  }
}

window.addEventListener("hashchange", () => activate(routeFromHash()));

/* ------------------------------------------------------------------ */
/* device home + shared state                                          */
/* ------------------------------------------------------------------ */

function applyStateSnapshot(data) {
  setConn(data.connected);
  state.port = data.port || state.port;
  if (data.bt_mac) state.btMac = data.bt_mac;
  if (data.product) state.product = data.product;
  if (typeof data.color_index === "number" && data.color_index >= 0) {
    const vars = productVariants();
    if (data.color_index < vars.length) state.colorIndex = data.color_index;
  }
  if (data.firmware) {
    state.firmware = data.firmware;
    els.fwValue.textContent = data.firmware;
  }
  if (typeof data.firmware_update === "boolean") {
    state.firmwareUpdate = data.firmware_update;
    if (els.fwDot) els.fwDot.hidden = !data.firmware_update;
  }
  state.battery = data.battery || { left: null, right: null, case: null };
  state.anc = data.anc ?? null;
  state.game = data.game ?? null;
  state.space = data.space ?? null;
  if (typeof data.dual_device === "boolean" || data.dual_device === null) state.dualDevice = data.dual_device;
  state.error = data.error || null;
}

function renderHome(data) {
  applyStateSnapshot(data);
  renderDevicesTab();
  updateHeroAnimation(false);

  const feats = state.product?.features || DEFAULT_PRODUCT.features;
  if (els.ancCard) els.ancCard.hidden = !feats.anc;
  if (els.spaceRow) els.spaceRow.hidden = !feats.space_audio && state.space === null;
  if (els.keysCard) els.keysCard.hidden = feats.ear_control === false;
  if (els.gameRow) els.gameRow.hidden = feats.game_mode === false;
  if (els.dualRow) els.dualRow.hidden = !feats.dual_device;
  if (els.findRow) els.findRow.hidden = !feats.find_ear;
  if (els.renameRow) els.renameRow.hidden = !feats.edit_name;
  if (els.dualSwitch) {
    els.dualSwitch.setAttribute("aria-checked", String(state.dualDevice === true));
    els.dualSwitch.disabled = !state.connected || state.dualDevice === null;
  }

  const batt = state.battery;
  setBatteryCell(els.cellLeft, els.earLeftIcon, els.lvlLeft, els.bleLeft, els.battLeft, batt.left, "left");
  setBatteryCell(els.cellRight, els.earRightIcon, els.lvlRight, els.bleRight, els.battRight, batt.right, "right");
  setBatteryCell(els.cellCase, els.earCaseIcon, els.lvlCase, null, els.battCase, batt.case, "case");

  for (const btn of els.modes) {
    const mode = Number(btn.dataset.mode);
    btn.setAttribute("aria-pressed", String(state.anc === mode));
  }

  if (state.anc == null) {
    els.label.textContent = state.connected ? "Mode unknown" : "Device not connected";
    els.label.dataset.mode = "";
  } else {
    els.label.textContent = data.anc_label || LABEL[state.anc] || String(state.anc);
    els.label.dataset.mode = String(state.anc);
  }

  els.game.setAttribute("aria-checked", String(state.game === true));
  els.spaceSwitch.setAttribute("aria-checked", String(state.space === true));
  els.spaceSwitch.disabled = !state.connected || state.space === null;

  els.factStatus.textContent = state.connected ? "Connected" : "Disconnected";
  els.factPort.textContent = data.port || "auto";
  els.factError.textContent = data.error || "";
  els.factError.hidden = !data.error;

  if (!state.connected) {
    if (/unbound/i.test(data.error || "")) {
      setStatus(els.status, "Device unbound. Reconnect to use the buds again.", null);
    } else {
      setStatus(els.status, friendlyError(data.error), "bad");
    }
  } else setStatus(els.status, "", null);

  setBusy(false);
}

async function unbindDevice() {
  if (state.busy) return;
  els.unbindSheet.hidden = true;
  setBusy(true);
  try {
    renderHome(await api("/api/unbind", { method: "POST", body: "{}" }));
    navigate("devices");
  } catch (err) {
    setBusy(false);
    failure(err, els.status);
  }
}

async function refreshState() {
  if (state.busy || state.polling || document.hidden) return;
  if (!["home", "devices", "my-devices"].includes(state.screen)) return;
  state.polling = true;
  try {
    renderHome(await api("/api/state"));
  } catch (err) {
    setConn(false);
    state.error = String(err.message || err);
    renderDevicesTab();
    if (state.screen === "home") {
      setStatus(els.status, friendlyError(state.error), "bad");
    }
  } finally {
    state.polling = false;
  }
}

async function loadDeviceLite() {
  if (state.fwLoaded) return;
  try {
    const data = await api("/api/device");
    state.fwLoaded = true;
    if (data.firmware) {
      state.firmware = data.firmware;
      els.fwValue.textContent = data.firmware;
    }
    if (data.info?.bt_mac) {
      state.btMac = data.info.bt_mac;
      renderDevicesTab();
    }
  } catch {
    /* informational only */
  }
}

async function chooseMode(mode) {
  if (state.busy || !state.connected) return;
  if (state.anc === mode) return;
  if (Date.now() - state.lastWrite < 500) return;

  state.lastWrite = Date.now();
  setBusy(true);
  try {
    renderHome(await api("/api/anc", { method: "POST", body: JSON.stringify({ mode }) }));
  } catch (err) {
    setBusy(false);
    failure(err, els.status);
    refreshState();
  }
}

async function toggleGame() {
  if (state.busy || !state.connected || state.game === null) return;
  if (Date.now() - state.lastWrite < 500) return;

  state.lastWrite = Date.now();
  const want = !state.game;
  setBusy(true);
  try {
    renderHome(await api("/api/game", { method: "POST", body: JSON.stringify({ on: want }) }));
  } catch (err) {
    setBusy(false);
    failure(err, els.status);
    refreshState();
  }
}

async function toggleSpace() {
  if (state.busy || !state.connected || state.space === null) return;
  if (Date.now() - state.lastWrite < 500) return;

  state.lastWrite = Date.now();
  const want = !state.space;
  setBusy(true);
  try {
    renderHome(await api("/api/space", { method: "POST", body: JSON.stringify({ on: want }) }));
  } catch (err) {
    setBusy(false);
    failure(err, els.status);
    refreshState();
  }
}

/* ------------------------------------------------------------------ */
/* search and pair                                                     */
/* ------------------------------------------------------------------ */

let catalogPromise = null;

function loadCatalog() {
  if (!catalogPromise) {
    catalogPromise = api("/api/catalog")
      .then((data) => (Array.isArray(data.products) ? data.products : []))
      .catch(() => {
        catalogPromise = null;
        return [];
      });
  }
  return catalogPromise;
}

function matchCatalogProduct(list, info) {
  const rows = Array.isArray(list) ? list : [];
  const pid = info?.product_id;
  const dt = info?.device_type;
  const wanted = String(info?.model_name || info?.name || "").trim().toLowerCase();
  let hit = null;
  if (pid != null) hit = rows.find((p) => Number(p.product_id) === Number(pid)) || null;
  if (!hit && dt != null) hit = rows.find((p) => Number(p.device_type) === Number(dt)) || null;
  if (!hit && wanted) {
    hit = rows.find((p) => String(p.name || "").trim().toLowerCase() === wanted) || null;
  }
  if (!hit && wanted) {
    hit = rows.find((p) => {
      const n = String(p.name || "").trim().toLowerCase();
      return n.length > 2 && wanted.includes(n);
    }) || null;
  }
  return hit;
}

function variantImageFor(product, colorIndex) {
  const vars = Array.isArray(product?.variants) && product.variants.length ? product.variants : null;
  if (!vars) return "";
  const i = Number.isInteger(colorIndex) && colorIndex >= 0 && colorIndex < vars.length ? colorIndex : 0;
  return vars[i]?.case_img || vars[0]?.case_img || "";
}

function resolvePortCard(port, catalogList, connectedState) {
  const fallback = activeVariant().case_img || DEFAULT_IMAGE;
  const connectedProduct = connectedState?.product || state.product;
  const isCurrent = Boolean(
    connectedState?.connected && port?.device && port.device === connectedState.port
  );
  const hit = matchCatalogProduct(catalogList, port);
  let image = port.thumb || port.image || "";
  if (!image && hit) image = hit.thumb || "";
  if (isCurrent && connectedProduct) {
    const ci = connectedState?.color_index ?? state.colorIndex ?? port.color_index;
    image = variantImageFor(connectedProduct, ci) || image;
  }
  let name = port.model_name || port.name || (hit ? hit.name : "");
  if (!name && isCurrent) name = connectedProduct?.name || "";
  if (!name) {
    name = port.recommended
      ? (connectedProduct?.name || "oraimo Audio")
      : (port.description || "Bluetooth SPP Device");
  }
  return { name, image: image || fallback, action: isCurrent ? "Open" : "Connect" };
}

function resolveBeaconCard(beacon, catalogList) {
  const fallback = activeVariant().case_img || DEFAULT_IMAGE;
  const hit = matchCatalogProduct(catalogList, beacon);
  const image = beacon.thumb || beacon.image || (hit ? hit.thumb : "") || fallback;
  const name = beacon.model_name || beacon.name || (hit ? hit.name : "") || "oraimo BLE Device";
  return { name, image };
}

async function runSearch() {
  els.searchSpinner.hidden = false;
  els.searchStatus.textContent = "Searching...";
  els.searchResults.hidden = true;
  els.searchResults.innerHTML = "";
  els.reSearchBtn.hidden = true;

  try {
    const [portsRes, stateRes, catalogList] = await Promise.all([
      api("/api/ports?scan=1"),
      api("/api/state").catch((e) => ({ connected: false, error: e.message })),
      loadCatalog(),
    ]);
    applyStateSnapshot(stateRes);
    const ports = portsRes.ports || [];
    const beacons = portsRes.beacons || [];
    els.searchSpinner.hidden = true;

    if (!ports.length && !beacons.length) {
      els.searchStatus.textContent = "No Bluetooth audio device found";
      els.reSearchBtn.hidden = false;
      return;
    }

    els.searchStatus.textContent = stateRes.connected ? "Connected Device" : "Available Device(s)";
    els.searchResults.hidden = false;
    const cards = ports.map((p) => {
      const card = resolvePortCard(p, catalogList, stateRes);
      const mac = p.mac || state.btMac || "";
      return `
        <button class="search-port-card" type="button" data-connect-port="${esc(p.device)}" data-device-type="${esc(p.device_type || "")}">
          <img class="blur-up" src="${esc(card.image)}" data-blur="loading" data-fallback="${esc(DEFAULT_IMAGE)}" alt="${esc(card.name)}" draggable="false">
          <div class="search-port-info">
            <b>${esc(card.name)}</b>
            <small>${esc(p.device)}${mac ? ` ? ${esc(mac)}` : ""}</small>
          </div>
          <span class="search-port-action">${esc(card.action)}</span>
        </button>`;
    });
    for (const b of beacons) {
      if (ports.some((p) => p.mac && b.mac && p.mac === b.mac)) continue;
      const card = resolveBeaconCard(b, catalogList);
      cards.push(`
        <div class="search-port-card" style="opacity:.78">
          <img class="blur-up" src="${esc(card.image)}" data-blur="loading" data-fallback="${esc(DEFAULT_IMAGE)}" alt="${esc(card.name)}" draggable="false">
          <div class="search-port-info">
            <b>${esc(card.name)}</b>
            <small>BLE ${esc(b.mac || b.ble_address)} ? Pair in OS Bluetooth settings</small>
          </div>
          <span class="search-port-action">BLE</span>
        </div>`);
    }
    els.searchResults.innerHTML = cards.join("");
    els.reSearchBtn.hidden = false;
  } catch (err) {
    els.searchSpinner.hidden = true;
    els.searchStatus.textContent = err.message || "Search failed";
    els.reSearchBtn.hidden = false;
  }
}

async function connectFromPort(port, deviceType = null) {
  els.searchSpinner.hidden = false;
  els.searchStatus.textContent = `Connecting ${port}...`;
  try {
    const data = deviceType
      ? await api("/api/model", {
          method: "POST",
          body: JSON.stringify({ port, device_type: Number(deviceType) }),
        })
      : await api("/api/reconnect", {
          method: "POST",
          body: JSON.stringify({ port }),
        });
    renderHome(data);
    state.fwLoaded = false;
    navigate("home");
  } catch (err) {
    els.searchSpinner.hidden = true;
    els.searchStatus.textContent = friendlyError(err.message);
  }
}

/* ------------------------------------------------------------------ */
/* language                                                            */
/* ------------------------------------------------------------------ */

function renderLanguages() {
  els.langList.innerHTML = LANGUAGES.map((item) => `
    <button class="lang-row" type="button" role="radio" data-lang="${item.code}"
            aria-checked="${item.code === state.draftLang}">
      <span>${item.label}</span>
      <span class="lang-radio" aria-hidden="true"></span>
    </button>`).join("");
  els.saveLang.disabled = state.draftLang === state.savedLang;
}

/* ------------------------------------------------------------------ */
/* firmware update                                                     */
/* ------------------------------------------------------------------ */

function stopFirmwarePolling() {
  otaPollSeq += 1;
  clearTimeout(otaPollTimer);
  otaPollTimer = null;
}

function renderFirmwareAudit(st) {
  if (!els.fwAuditRow || !st) return;
  const hasAudit = Boolean(st.audit_enabled || st.audit_log_id);
  els.fwAuditRow.hidden = !hasAudit;
  if (!hasAudit) return;
  const count = Number(st.audit_event_count || 0);
  if (els.fwAuditBadge) {
    const label = st.active ? "Recording Debug Audit" : "Debug Audit Saved";
    els.fwAuditBadge.textContent = `${label}: ${count} event${count === 1 ? "" : "s"}`;
  }
  if (els.fwAuditDownloadBtn) {
    const href = st.audit_download_url || (st.audit_log_id
      ? `/api/firmware/audit-log?id=${encodeURIComponent(st.audit_log_id)}`
      : "/api/firmware/audit-log");
    els.fwAuditDownloadBtn.href = href;
    if (st.audit_log_id) els.fwAuditDownloadBtn.setAttribute("download", st.audit_log_id);
  }
}

function renderFirmwareProgress(st) {
  if (!st) return;
  if (els.fwProgressBox) els.fwProgressBox.hidden = false;
  if (els.fwProgressFill) els.fwProgressFill.style.width = `${st.progress || 0}%`;
  if (els.fwProgressMsg) els.fwProgressMsg.textContent = st.message || st.phase || "";
  if (els.fwCancelBtn) els.fwCancelBtn.hidden = !st.active || !st.cancel_allowed;
  renderFirmwareAudit(st);
}

function startFirmwarePolling() {
  stopFirmwarePolling();
  const seq = otaPollSeq;
  const poll = async () => {
    try {
      const st = await api("/api/firmware/progress");
      if (seq !== otaPollSeq) return;
      renderFirmwareProgress(st);
      if (!st.active) {
        otaPollTimer = null;
        if (st.phase === "done") {
          if (els.fwUpgradeBtn) els.fwUpgradeBtn.textContent = "Completed";
          state.fwLoaded = false;
          setTimeout(loadFirmware, 2500);
        } else if (els.fwUpgradeBtn) {
          els.fwUpgradeBtn.disabled = false;
          els.fwUpgradeBtn.textContent = "Retry Upgrade";
        }
        return;
      }
    } catch {
      if (seq === otaPollSeq) otaPollTimer = null;
      return;
    }
    // Schedule the next poll only after this response, so a slow response
    // never overlaps a newer one and out-of-order replies cannot stick the UI.
    if (seq === otaPollSeq) otaPollTimer = setTimeout(poll, 600);
  };
  otaPollTimer = setTimeout(poll, 600);
}

async function loadFirmware() {
  els.fwLoading.hidden = false;
  els.fwNoUpdate.hidden = true;
  if (els.fwCloudNote) els.fwCloudNote.hidden = true;
  if (els.fwSafetyNote) els.fwSafetyNote.hidden = true;
  if (els.fwUpgradeCard) els.fwUpgradeCard.hidden = true;
  if (els.fwCancelBtn) els.fwCancelBtn.hidden = true;
  els.fwCurrent.textContent = state.firmware
    ? `Current firmware version v${state.firmware.replace(/^v/i, "")}`
    : "Checking firmware version…";

  // A flash may already be running (page reload or navigating back): reattach
  // to the live OTA job instead of presenting a misleading Upgrade button.
  try {
    const prog = await api("/api/firmware/progress");
    if (prog && prog.active) {
      els.fwLoading.hidden = true;
      if (els.fwUpgradeCard) els.fwUpgradeCard.hidden = false;
      if (els.fwNewVer) els.fwNewVer.textContent = `Updating to ${prog.target_version || "new firmware"}`;
      if (els.fwReleaseNotes) {
        els.fwReleaseNotes.textContent = "Firmware update in progress. Keep the earbuds close to this computer.";
      }
      if (els.fwUpgradeBtn) {
        els.fwUpgradeBtn.disabled = true;
        els.fwUpgradeBtn.textContent = "Updating…";
      }
      if (els.fwCancelBtn) els.fwCancelBtn.disabled = false;
      renderFirmwareProgress(prog);
      startFirmwarePolling();
      return;
    }
  } catch {
    /* progress endpoint unavailable; fall through to the normal check */
  }

  try {
    const devData = await api("/api/device");
    state.fwLoaded = true;
    if (devData.product) state.product = devData.product;
    applyVariantAssets();
    if (devData.firmware) {
      state.firmware = devData.firmware;
      els.fwValue.textContent = dataVersionClean(devData.firmware);
      els.fwCurrent.textContent = `Current firmware version v${dataVersionClean(devData.firmware)}`;
    } else {
      els.fwCurrent.textContent = "Current firmware version —";
    }

    const chk = await api("/api/firmware/check?refresh=1");
    state.fwCheck = chk;
    state.firmwareUpdate = Boolean(chk.has_update);
    if (els.fwDot) els.fwDot.hidden = !state.firmwareUpdate;
    els.fwLoading.hidden = true;

    if (els.fwSafetyNote && chk.ota_safe === false && chk.block_reason) {
      els.fwSafetyNote.hidden = false;
      els.fwSafetyNote.dataset.tone = "warn";
      els.fwSafetyNote.textContent = chk.block_reason;
    } else if (els.fwSafetyNote && chk.battery_ok === false && chk.battery_reason) {
      els.fwSafetyNote.hidden = false;
      els.fwSafetyNote.dataset.tone = "warn";
      els.fwSafetyNote.textContent = chk.battery_reason;
    } else if (els.fwSafetyNote && chk.double_backup === true) {
      els.fwSafetyNote.hidden = false;
      els.fwSafetyNote.dataset.tone = "ok";
      els.fwSafetyNote.textContent = "Dual-backup flash verified (safe recovery supported).";
    }

    if (chk.has_update && els.fwUpgradeCard) {
      els.fwNoUpdate.hidden = true;
      els.fwUpgradeCard.hidden = false;
      els.fwNewVer.textContent = `New version ${chk.latest_version}`;
      els.fwReleaseNotes.textContent = chk.release_notes || "Performance improvements and bug fixes.";
      if (els.fwUpgradeBtn) {
        const blocked = chk.ota_safe === false || chk.battery_ok === false;
        els.fwUpgradeBtn.disabled = blocked;
        els.fwUpgradeBtn.textContent = chk.ota_safe === false
          ? "Use Phone App (Single-Backup Flash)"
          : (chk.battery_ok === false ? "Battery Must Be > 20%" : "Upgrade");
      }
      if (els.fwProgressBox) els.fwProgressBox.hidden = true;
    } else {
      els.fwNoUpdate.hidden = false;
      els.fwNoUpdate.textContent = chk.ok ? "No available update" : (chk.error || "No available update");
      if (els.fwCloudNote && chk.ok) {
        els.fwCloudNote.hidden = false;
        els.fwCloudNote.textContent = chk.latest_version
          ? `Latest on server (${chk.ota_tn}): ${chk.latest_version}`
          : `Checked ${chk.ota_tn} on oraimo cloud`;
      }
    }
  } catch (err) {
    els.fwLoading.hidden = true;
    els.fwNoUpdate.hidden = false;
    els.fwNoUpdate.textContent = friendlyError(err.message);
  }
}

function dataVersionClean(v) {
  return String(v || "").replace(/^v/i, "");
}

function syncFwConfirmButtons() {
  const checked = Boolean(els.fwAckCheck && els.fwAckCheck.checked);
  if (els.confirmFwUpgrade) els.confirmFwUpgrade.disabled = !checked;
  if (els.confirmFwUpgradeAudit) els.confirmFwUpgradeAudit.disabled = !checked;
}

function requestFirmwareUpgrade() {
  if (!els.fwUpgradeBtn || els.fwUpgradeBtn.disabled) return;
  if (state.fwCheck && state.fwCheck.ota_safe === false) return;
  if (els.fwConfirmSheet) {
    if (els.fwAckCheck) els.fwAckCheck.checked = false;
    syncFwConfirmButtons();
    els.fwConfirmSheet.hidden = false;
    const body = els.fwConfirmSheet.querySelector(".fw-exp-body");
    if (body) body.scrollTop = 0;
    if (els.cancelFwUpgrade) els.cancelFwUpgrade.focus({ preventScroll: true });
  } else {
    startFirmwareUpgrade(true, true);
  }
}

async function startFirmwareUpgrade(confirmed = false, debugAudit = false) {
  if (!els.fwUpgradeBtn || !confirmed) return;
  if (els.fwConfirmSheet) els.fwConfirmSheet.hidden = true;
  els.fwUpgradeBtn.disabled = true;
  if (els.fwCancelBtn) els.fwCancelBtn.hidden = true;
  if (els.fwProgressBox) els.fwProgressBox.hidden = false;
  if (els.fwProgressFill) els.fwProgressFill.style.width = "3%";
  if (els.fwProgressMsg) {
    els.fwProgressMsg.textContent = debugAudit
      ? "Starting high-verbosity debug audit & validating earbuds..."
      : "Validating earbuds & downloading firmware...";
  }
  if (els.fwAuditRow) els.fwAuditRow.hidden = !debugAudit;
  try {
    const startRes = await api("/api/firmware/update", {
      method: "POST",
      body: JSON.stringify({ confirmed: true, debug_audit: Boolean(debugAudit) }),
    });
    if (els.fwCancelBtn) {
      els.fwCancelBtn.hidden = !startRes.cancel_allowed;
      els.fwCancelBtn.disabled = false;
    }
    renderFirmwareAudit({ ...startRes, active: true });
    startFirmwarePolling();
  } catch (err) {
    els.fwUpgradeBtn.disabled = false;
    if (els.fwCancelBtn) els.fwCancelBtn.hidden = true;
    if (els.fwProgressMsg) els.fwProgressMsg.textContent = friendlyError(err.message);
    if (debugAudit) {
      try {
        const st = await api("/api/firmware/progress");
        renderFirmwareAudit(st);
      } catch {
        /* ignore */
      }
    }
  }
}

async function cancelFirmwareUpgrade() {
  if (!els.fwCancelBtn) return;
  els.fwCancelBtn.disabled = true;
  try {
    await api("/api/firmware/cancel", { method: "POST", body: "{}" });
  } catch (err) {
    if (els.fwProgressMsg) els.fwProgressMsg.textContent = friendlyError(err.message);
    els.fwCancelBtn.disabled = false;
  }
}

/* ------------------------------------------------------------------ */
/* chart                                                               */
/* ------------------------------------------------------------------ */

function geometry(height, bottom, left = 36, right = 8) {
  const W = 360;
  const top = 10;
  const step = (W - left - right) / 6;
  return {
    W,
    left,
    right,
    top,
    bottom,
    xs: (i) => left + i * step,
    ys: (v) => top + ((10 - v) / 20) * (bottom - top),
  };
}

function bezierPath(points, intensity = 0.2) {
  if (!points.length) return "";
  let d = `M${points[0][0]},${points[0][1]}`;
  for (let i = 0; i < points.length - 1; i++) {
    const p0 = points[i];
    const p1 = points[i + 1];
    const prev = points[i - 1] || p0;
    const next = points[i + 2] || p1;
    const c1x = p0[0] + (p1[0] - prev[0]) * intensity;
    const c2x = p1[0] - (next[0] - p0[0]) * intensity;
    d += ` C${c1x},${p0[1]} ${c2x},${p1[1]} ${p1[0]},${p1[1]}`;
  }
  return d;
}

function drawChart(svg, values, opts) {
  const g = geometry(opts.height, opts.bottom, opts.left, opts.right);
  const pts = values.map((v, i) => [g.xs(i), g.ys(v)]);
  const line = bezierPath(pts);
  const id = `eqfill-${opts.id}`;
  const accent = opts.color || "#82e600";
  const fill = opts.fillColor || accent;
  let out = "";

  if (opts.fill) {
    out += `<defs><linearGradient id="${id}" gradientUnits="userSpaceOnUse"
      x1="0" y1="${g.top}" x2="0" y2="${g.bottom}">
      <stop offset="0" stop-color="${fill}" stop-opacity=".149"/>
      <stop offset=".5" stop-color="${fill}" stop-opacity=".102"/>
      <stop offset="1" stop-color="${fill}" stop-opacity=".051"/>
    </linearGradient></defs>`;
  }

  for (let i = 0; i < 7; i++) {
    out += `<line x1="${g.xs(i)}" y1="${g.top}" x2="${g.xs(i)}" y2="${g.bottom}"
      stroke="#373F45" stroke-width="1" vector-effect="non-scaling-stroke"/>`;
  }

  for (const v of [10, 5, 0, -5, -10]) {
    out += `<text x="${g.left - 2}" y="${g.ys(v) + 3}" text-anchor="end"
      fill="#a9a9a9" font-size="10" font-family="Segoe UI, system-ui, sans-serif">${v > 0 ? "+" : ""}${v}db</text>`;
  }
  for (let i = 0; i < 7; i++) {
    out += `<text x="${g.xs(i)}" y="${opts.labelY}" text-anchor="middle"
      fill="#a9a9a9" font-size="10" font-family="Segoe UI, system-ui, sans-serif">${X_LABELS[i]}</text>`;
  }

  if (opts.fill) {
    const area = `${line} L${g.xs(6)},${g.bottom} L${g.xs(0)},${g.bottom} Z`;
    out += `<path d="${area}" fill="url(#${id})"/>`;
  }
  out += `<path d="${line}" fill="none" stroke="${accent}" stroke-width="2"
    stroke-linecap="round" stroke-linejoin="round" vector-effect="non-scaling-stroke"/>`;

  if (opts.circles) {
    for (const [cx, cy] of pts) {
      out += `<circle cx="${cx}" cy="${cy}" r="4.2" fill="${accent}"/>`;
    }
  }

  svg.innerHTML = out;
}

/* ------------------------------------------------------------------ */
/* equalizer                                                           */
/* ------------------------------------------------------------------ */

function eqValues() {
  let values = state.eq?.values || [];
  if (state.eq?.mode === 7 && values.every((v) => v === 0) && state.premium?.values) {
    values = state.premium.values;
  }
  const out = [];
  for (let i = 0; i < 7; i++) out.push(values[i] ?? 0);
  return out;
}

function drawEqChart() {
  drawChart(els.eqChart, eqValues(), {
    id: "main",
    height: 250,
    bottom: 218,
    labelY: 238,
    fill: true,
    circles: true,
    color: "#82e600",
    fillColor: "#82e600",
  });
}

function presetKey(name) {
  const key = String(name || "").toLowerCase();
  return PRESET_ICONS[key] || "custom";
}

function sameCurve(a, b) {
  return (
    Array.isArray(a) &&
    Array.isArray(b) &&
    a.length === b.length &&
    a.every((v, i) => v === b[i])
  );
}

function exclusiveKey(preset) {
  return preset.key || preset.name;
}

function selectedPreset(data) {
  const eq = data.eq;
  if (!eq) return null;
  if (eq.mode >= 1 && eq.mode <= 5) return `mode:${eq.mode}`;
  if (eq.mode === 7) return "mode:7";
  if (eq.mode === 8) return "mode:8";
  if (eq.mode === 6) {
    const ex = data.exclusive;
    if (ex && !ex.available) {
      const hit = (ex.presets || []).find((p) => sameCurve(p.values, eq.values));
      if (hit) return `exclusive:${exclusiveKey(hit)}`;
    }
    const match = (data.custom || []).find((p) => sameCurve(p.values, eq.values));
    return match ? `custom:${match.index}` : null;
  }
  return null;
}

function renderExclusive(exclusive, selected) {
  const presets = Array.isArray(exclusive?.presets) ? exclusive.presets : [];
  if (els.exclusiveSection) els.exclusiveSection.hidden = presets.length === 0;
  if (!els.exclusiveGrid) return;
  if (!presets.length) {
    els.exclusiveGrid.innerHTML = "";
    return;
  }
  const available = Boolean(exclusive.available);
  let anyActive = false;
  const tiles = [];
  for (const preset of presets) {
    const key = exclusiveKey(preset);
    // SpaceBox models send the firmware's own mode; every other model sends
    // the curve as a Custom EQ write, so it is matched by its readback values.
    const active = available
      ? selected === `mode:${preset.mode}`
      : selected === `exclusive:${key}`;
    if (active) anyActive = true;
    const target = available
      ? `data-mode="${esc(preset.mode)}"`
      : `data-exclusive="${esc(key)}"`;
    tiles.push(`
      <button class="preset" type="button" ${target}
              aria-pressed="${active}" aria-label="${esc(preset.name)}">
        ${icon("eqPreset", presetKey(preset.name))}
        <span>${esc(preset.name)}</span>
      </button>`);
  }
  els.exclusiveGrid.innerHTML = tiles.join("");
  if (els.exclusiveBanner) els.exclusiveBanner.dataset.active = String(anyActive);
  if (els.exclusiveBadge) els.exclusiveBadge.textContent = anyActive ? "Active" : "Exclusive";
}

function renderEq(data) {
  setConn(data.connected !== false);
  state.eq = data.eq;
  state.premium = data.premium || null;
  state.exclusive = data.exclusive || null;
  state.custom = data.custom || [];
  if (data.mode_names) state.modeNames = data.mode_names;

  drawEqChart();

  const selected = selectedPreset(data);
  if (els.eqHiddenSection) {
    els.eqHiddenSection.hidden = !data.premium;
  }
  if (els.premiumBanner && data.premium) {
    const active = selected === "mode:7";
    els.premiumBanner.setAttribute("aria-pressed", String(active));
    if (els.premiumTitle && (data.premium.name || data.premium.hint)) {
      els.premiumTitle.textContent = data.premium.name || data.premium.hint;
    }
    if (els.premiumBadge) {
      els.premiumBadge.textContent = active ? "Active" : "Apply";
    }
  }
  const exclusive = data.exclusive;
  const exclusiveModes = new Set();
  if (exclusive && exclusive.available) {
    for (const p of exclusive.presets || []) exclusiveModes.add(Number(p.mode));
  }
  const grid = [];

  for (const preset of data.presets || []) {
    // Speaker modes are shown once, under the Exclusive section.
    if (exclusiveModes.has(Number(preset.mode))) continue;
    const key = `mode:${preset.mode}`;
    const pKey = presetKey(preset.name);
    grid.push(`
      <button class="preset" type="button" data-mode="${preset.mode}"
              aria-pressed="${selected === key}" aria-label="${esc(preset.name)}">
        ${icon("eqPreset", pKey)}
        <span>${esc(preset.name)}</span>
      </button>`);
  }

  for (const item of state.custom) {
    const key = `custom:${item.index}`;
    grid.push(`
      <button class="preset" type="button" data-custom="${item.index}"
              aria-pressed="${selected === key}" aria-label="${esc(item.name)}">
        ${icon("eqPreset", "custom")}
        <span>${esc(item.name)}</span>
        <span class="delete" role="button" tabindex="0" data-delete="${item.index}"
              aria-label="Delete ${esc(item.name)}">${icon("eqDelete")}</span>
      </button>`);
  }

  if (state.custom.length < MAX_CUSTOM) {
    grid.push(`
      <button class="preset" type="button" id="createEq" aria-label="Create">
        ${icon("eqCreate")}
        <span>Create</span>
      </button>`);
  }

  els.eqGrid.innerHTML = grid.join("");
  renderExclusive(exclusive, selected);
  const message = state.eqMessage;
  state.eqMessage = null;
  setStatus(els.eqStatus, message || "", null);
  setBusy(false);
}

async function loadEq() {
  setStatus(els.eqStatus, "Reading equalizer…", null);
  try {
    renderEq(await api("/api/eq"));
  } catch (err) {
    setBusy(false);
    failure(err, els.eqStatus);
  }
}

async function applyPreset(mode) {
  if (state.busy) return;
  if (Date.now() - state.lastWrite < 300) return;
  state.lastWrite = Date.now();
  setBusy(true);
  try {
    renderEq(await api("/api/eq", { method: "POST", body: JSON.stringify({ mode }) }));
  } catch (err) {
    setBusy(false);
    failure(err, els.eqStatus);
  }
}

async function applyExclusive(key) {
  const exclusive = state.exclusive;
  const preset = (exclusive?.presets || []).find((p) => exclusiveKey(p) === key);
  if (!preset) return;
  if (exclusive.available) {
    applyPreset(preset.mode);
    return;
  }
  if (state.busy) return;
  if (Date.now() - state.lastWrite < 300) return;
  state.lastWrite = Date.now();
  setBusy(true);
  try {
    // Not a native preset on this model: write the 10-band curve as Custom EQ.
    renderEq(await api("/api/eq", {
      method: "POST",
      body: JSON.stringify({ mode: 6, values: preset.values }),
    }));
  } catch (err) {
    setBusy(false);
    failure(err, els.eqStatus);
  }
}

async function applyCustom(index) {
  const item = state.custom.find((p) => p.index === index);
  if (!item || state.busy) return;
  if (Date.now() - state.lastWrite < 300) return;
  state.lastWrite = Date.now();
  setBusy(true);
  try {
    renderEq(await api("/api/eq", {
      method: "POST",
      body: JSON.stringify({ mode: 6, values: item.values }),
    }));
  } catch (err) {
    setBusy(false);
    failure(err, els.eqStatus);
  }
}

function openDelete(index) {
  const item = state.custom.find((p) => p.index === index);
  if (!item) return;
  state.deleteIndex = index;
  els.deleteSheet.hidden = false;
}

async function deleteCustom() {
  if (state.deleteIndex == null) return;
  els.deleteSheet.hidden = true;
  setBusy(true);
  try {
    await api("/api/eq/custom/delete", {
      method: "POST",
      body: JSON.stringify({ index: state.deleteIndex }),
    });
    state.deleteIndex = null;
    state.eqMessage = "Custom equalizer deleted.";
    await loadEq();
  } catch (err) {
    setBusy(false);
    failure(err, els.eqStatus);
  }
}

/* ------------------------------------------------------------------ */
/* edit equalizer                                                      */
/* ------------------------------------------------------------------ */

function setEditing(values) {
  for (let i = 0; i < 10; i++) state.editing[i] = values?.[i] ?? 0;
  positionThumbs();
}

function drawEditChart() {
  drawChart(els.editChart, state.editing.slice(0, 7), {
    id: "edit",
    height: 220,
    bottom: 192,
    labelY: 212,
    left: 40,
    right: 10,
    fill: true,
    circles: false,
  });
}

function positionThumbs() {
  for (let i = 0; i < sliderEls.length; i++) {
    const col = sliderEls[i];
    const value = state.editing[i] ?? 0;
    const h = col.clientHeight;
    const top = ((10 - value) / 20) * Math.max(0, h - THUMB);
    const thumb = col.firstElementChild;
    if (thumb) thumb.style.top = `${top}px`;
    const badge = col.querySelector(".vslide-val");
    if (badge) {
      badge.style.top = `${top}px`;
      badge.textContent = `${value > 0 ? "+" : ""}${value}`;
    }
    col.setAttribute("aria-valuenow", String(value));
    col.setAttribute("aria-valuetext", `${value > 0 ? "+" : ""}${value} dB at ${X_LABELS[i]} Hz`);
  }
}

function setBand(band, value) {
  const next = Math.max(-10, Math.min(10, value));
  if (state.editing[band] === next) return;
  state.editing[band] = next;
  state.editDirty = true;
  positionThumbs();
  drawEditChart();
}

function writeEditPreview() {
  state.editDirty = true;
  clearTimeout(previewTimer);
  previewTimer = setTimeout(() => {
    const values = [...state.editing];
    previewChain = previewChain.catch(() => {}).then(async () => {
      try {
        const data = await api("/api/eq", {
          method: "POST",
          body: JSON.stringify({ mode: 6, values }),
        });
        state.eq = data.eq;
      } catch (err) {
        failure(err, els.editStatus);
      }
    });
  }, 250);
}

function bindSlider(col, band) {
  let active = false;

  const apply = (event) => {
    const rect = col.getBoundingClientRect();
    const usable = rect.height - THUMB;
    const y = event.clientY - rect.top - THUMB / 2;
    const ratio = usable > 0 ? Math.min(1, Math.max(0, y / usable)) : 0.5;
    setBand(band, Math.round(10 - ratio * 20));
  };

  col.addEventListener("pointerdown", (event) => {
    if (state.busy) return;
    active = true;
    col.setPointerCapture(event.pointerId);
    col.classList.add("active");
    apply(event);
    event.preventDefault();
  });

  col.addEventListener("pointermove", (event) => {
    if (!active) return;
    apply(event);
    event.preventDefault();
  });

  const finish = (event) => {
    if (!active) return;
    active = false;
    col.classList.remove("active");
    if (col.hasPointerCapture(event.pointerId)) col.releasePointerCapture(event.pointerId);
    writeEditPreview();
  };

  col.addEventListener("pointerup", finish);
  col.addEventListener("pointercancel", finish);

  col.addEventListener("keydown", (event) => {
    const delta = event.key === "ArrowUp" ? 1 : event.key === "ArrowDown" ? -1 : 0;
    if (!delta || state.busy) return;
    event.preventDefault();
    setBand(band, state.editing[band] + delta);
    writeEditPreview();
  });

  col.addEventListener("wheel", (event) => {
    if (state.busy) return;
    event.preventDefault();
    const delta = event.deltaY < 0 ? 1 : -1;
    setBand(band, state.editing[band] + delta);
    writeEditPreview();
  }, { passive: false });

  col.addEventListener("dblclick", () => {
    if (state.busy) return;
    setBand(band, 0);
    writeEditPreview();
  });
}

function buildSliders() {
  els.editSliders.innerHTML = "";
  sliderEls.length = 0;
  X_LABELS.forEach((label, i) => {
    const col = document.createElement("div");
    col.className = "vslide";
    col.dataset.band = String(i);
    col.setAttribute("role", "slider");
    col.setAttribute("aria-label", `${label} Hz`);
    col.setAttribute("aria-valuemin", "-10");
    col.setAttribute("aria-valuemax", "10");
    col.setAttribute("aria-orientation", "vertical");
    col.tabIndex = 0;
    col.innerHTML = `<span class="vthumb">${icon("eqThumb")}</span><span class="vslide-val" aria-hidden="true">0</span>`;
    els.editSliders.appendChild(col);
    sliderEls.push(col);
    bindSlider(col, i);
  });
  positionThumbs();
}

function renderEdit() {
  if (!state.editSnapshot) {
    if (state.eq) {
      state.editSnapshot = { mode: state.eq.mode, values: [...(state.eq.values || [])] };
    } else {
      api("/api/eq").then((data) => {
        if (!state.editSnapshot && data.eq) {
          state.eq = data.eq;
          state.editSnapshot = { mode: data.eq.mode, values: [...(data.eq.values || [])] };
        }
      }).catch(() => {});
    }
  }
  drawEditChart();
  positionThumbs();
  setStatus(els.editStatus, "", null);
  setBusy(false);
}

function openEditor() {
  state.editSnapshot = state.eq
    ? { mode: state.eq.mode, values: [...(state.eq.values || [])] }
    : null;
  state.editDirty = false;
  setEditing([0, 0, 0, 0, 0, 0, 0, 0, 0, 0]);
  navigate("edit");
}

async function restoreEditSnapshot() {
  clearTimeout(previewTimer);
  previewTimer = null;
  const snap = state.editSnapshot;
  const dirty = state.editDirty;
  state.editSnapshot = null;
  state.editDirty = false;
  if (!dirty || !snap || snap.mode == null) return false;
  try {
    await previewChain.catch(() => {});
    const body = snap.mode === 6
      ? { mode: 6, values: snap.values.length === 10 ? snap.values : [0, 0, 0, 0, 0, 0, 0, 0, 0, 0] }
      : { mode: snap.mode };
    pendingEq = await api("/api/eq", { method: "POST", body: JSON.stringify(body) });
    if (state.screen === "eq") {
      const data = pendingEq;
      pendingEq = null;
      renderEq(data);
    }
    return true;
  } catch (err) {
    state.eqMessage = friendlyError(err.message);
    return false;
  }
}

async function cancelEditor() {
  if (state.busy) return;
  if (state.editDirty && state.editSnapshot) {
    setBusy(true);
    setStatus(els.editStatus, "Restoring previous equalizer…", null);
    await restoreEditSnapshot();
    setBusy(false);
  } else {
    state.editSnapshot = null;
    state.editDirty = false;
  }
  if (state.screen === "edit") navigate("eq");
}

async function saveCustom() {
  if (state.busy) return;
  if (state.custom.length >= MAX_CUSTOM) {
    setStatus(els.editStatus, "All five custom equalizer slots are in use.", "bad");
    return;
  }
  clearTimeout(previewTimer);
  previewTimer = null;
  setBusy(true);
  setStatus(els.editStatus, "Saving custom equalizer…", null);
  try {
    await previewChain.catch(() => {});
    const data = await api("/api/eq/custom", {
      method: "POST",
      body: JSON.stringify({ values: [...state.editing] }),
    });
    state.editSnapshot = null;
    state.editDirty = false;
    pendingEq = data;
    state.eqMessage = "Custom equalizer saved and applied.";
    navigate("eq");
  } catch (err) {
    setBusy(false);
    failure(err, els.editStatus);
  }
}

/* ------------------------------------------------------------------ */
/* key settings                                                        */
/* ------------------------------------------------------------------ */

function renderKeys() {
  const ear = state.ear;
  const rows = state.keys
    .filter((k) => k.ear === ear)
    .sort((a, b) => a.gesture - b.gesture);
  const modeId = state.earModes[String(ear)] ?? 0;
  const mode = state.keyModes.find((m) => m.id === modeId);

  els.tabLeft.setAttribute("aria-selected", String(ear === 1));
  els.tabRight.setAttribute("aria-selected", String(ear === 2));
  const v = activeVariant();
  els.earImage.src = ear === 1 ? (v.left_img || v.case_img) : (v.right_img || v.case_img);
  els.keyMode.textContent = mode ? mode.name : "None";

  if (!rows.length) {
    els.keyRows.innerHTML = `<p class="status">No touch gestures are exposed by this firmware.</p>`;
  } else {
    els.keyRows.innerHTML = rows.map((k, i) => {
      const [w, h] = GESTURE_SIZES[ear][k.gesture] || GESTURE_SIZES[ear][1];
      const gLabel = GESTURE_TITLES[ear][k.gesture] || k.gesture_name || `Gesture ${k.gesture}`;
      const aLabel = String(k.action_name ?? state.actions[String(k.action)] ?? "None").trimEnd();
      return `${i ? '<div class="key-divider"></div>' : ""}
      <div class="keyrow">
        <span class="gesture-icon" style="width:${w}px;height:${h}px">${icon("gesture", ear, k.gesture)}</span>
        <span class="keytext">
          <b>${esc(gLabel)}</b>
          <em>${esc(aLabel)}</em>
        </span>
      </div>`;
    }).join("");
  }

  setStatus(els.keyStatus, "", null);
  setBusy(false);
}

async function loadKeys() {
  setStatus(els.keyStatus, "Reading touch controls…", null);
  try {
    const data = await api("/api/keys");
    state.keys = data.keys || [];
    state.actions = data.actions || {};
    state.keyModes = data.modes || [];
    state.earModes = data.ear_modes || {};
    renderKeys();
  } catch (err) {
    setBusy(false);
    failure(err, els.keyStatus);
  }
}

function openKeyModes() {
  if (!state.connected) return;
  els.actionTitle.textContent = "Function";
  const current = state.earModes[String(state.ear)] ?? 0;
  els.actionList.innerHTML = state.keyModes.map((m) => `
    <button class="picker-item" type="button" data-mode="${m.id}"
            aria-selected="${m.id === current}" role="option">
      ${m.name}
    </button>`).join("");
  els.actionSheet.hidden = false;
  requestAnimationFrame(() => {
    const active = els.actionList.querySelector(`[data-mode="${current}"]`);
    if (active) active.scrollIntoView({ block: "center" });
    updatePickerFocus();
  });
}

function updatePickerFocus() {
  const wheel = els.actionList;
  const center = wheel.scrollTop + wheel.clientHeight / 2;
  for (const item of wheel.querySelectorAll(".picker-item")) {
    const itemCenter = item.offsetTop + item.offsetHeight / 2;
    const dist = Math.min(1, Math.abs(itemCenter - center) / 41);
    item.style.opacity = String(1 - dist * 0.55);
    item.style.transform = `scale(${1 - dist * 0.08})`;
  }
}

async function chooseKeyMode(mode) {
  if (state.busy) return;
  els.actionSheet.hidden = true;
  setBusy(true);
  setStatus(els.keyStatus, "Writing touch control…", null);
  try {
    const data = await api("/api/keys/mode", {
      method: "POST",
      body: JSON.stringify({ ear: state.ear, mode }),
    });
    state.keys = data.keys || [];
    state.actions = data.actions || state.actions;
    state.keyModes = data.modes || state.keyModes;
    state.earModes = data.ear_modes || state.earModes;
    renderKeys();
    setStatus(els.keyStatus, "Touch control updated and read back.", null);
  } catch (err) {
    setBusy(false);
    failure(err, els.keyStatus);
  }
}

/* ------------------------------------------------------------------ */
/* device info                                                         */
/* ------------------------------------------------------------------ */

function infoRow(label, value, copyable = false) {
  const display = value ?? "-";
  const btn = copyable && value
    ? `<button class="device-copy-btn" type="button" data-copy="${esc(String(value))}" aria-label="Copy ${esc(label)}">Copy</button>`
    : "";
  return `<div class="device-row"><dt>${esc(label)}</dt><dd>${esc(display)}${btn}</dd></div>`;
}

function renderDevice(data) {
  const info = data.info || {};
  const batt = data.battery || {};
  const caps = data.capabilities || {};
  const anc = (caps.anc_modes || []).map((m) => LABEL[m] || m).join(" · ");
  const mtu = Array.isArray(info.mtu)
    ? info.mtu.map((b) => b.toString(16).padStart(2, "0").toUpperCase()).join(" ")
    : null;
  const sys = typeof info.sys_expand === "number"
    ? `0x${info.sys_expand.toString(16).padStart(4, "0").toUpperCase()}`
    : null;

  els.deviceName.textContent = data.model || "oraimo SpaceBuds Neo+";
  els.deviceRows.innerHTML = `
    <section class="device-card">
      <h3>Device</h3>
      ${infoRow("Model", data.model)}
      ${infoRow("Firmware", info.firmware || data.firmware, true)}
      ${infoRow("U-Boot", info.uboot || data.uboot)}
      ${infoRow("SDK type", info.sdk_type)}
      ${infoRow("Protocol", info.protocol_version)}
    </section>
    <section class="device-card">
      <h3>Connection</h3>
      ${infoRow("Classic MAC", info.bt_mac, true)}
      ${infoRow("BLE MAC", info.ble_mac, true)}
      ${infoRow("Serial port", data.serial_port || data.port)}
      ${infoRow("MTU", mtu)}
      ${infoRow("System expand", sys)}
    </section>
    <section class="device-card">
      <h3>Battery</h3>
      ${infoRow("Left", batt.left == null ? "—" : `${batt.left}%`)}
      ${infoRow("Right", batt.right == null ? "—" : `${batt.right}%`)}
      ${infoRow("Case", batt.case == null ? "—" : `${batt.case}%`)}
    </section>
    <section class="device-card">
      <h3>Capabilities</h3>
      ${infoRow("Noise modes", anc)}
      ${infoRow("EQ presets", caps.eq_presets)}
      ${infoRow("Custom EQ slots", caps.eq_custom_slots)}
      ${infoRow("Spatial audio", caps.space_audio ? "Sound360 supported" : "—")}
      ${infoRow("Game mode", caps.game_mode ? "Supported" : "—")}
      ${infoRow("Touch gestures", caps.key_remap)}
    </section>`;
  setStatus(els.deviceStatus, "", null);
  setBusy(false);
}

async function loadDevice() {
  setStatus(els.deviceStatus, "Reading device information…", null);
  try {
    renderDevice(await api("/api/device"));
  } catch (err) {
    setBusy(false);
    failure(err, els.deviceStatus);
  }
}

/* ------------------------------------------------------------------ */
/* events                                                              */
/* ------------------------------------------------------------------ */

els.navDevice.addEventListener("click", () => navigate("devices"));
els.navMe.addEventListener("click", () => navigate("me"));

function handleDeviceListClick(event) {
  const unbindBtn = event.target.closest("[data-card-unbind]");
  if (unbindBtn) {
    event.stopPropagation();
    els.unbindSheet.hidden = false;
    return;
  }
  const card = event.target.closest("[data-open-device]");
  if (!card) return;
  if (!state.connected && /unbound/i.test(state.error || "")) {
    api("/api/reconnect", { method: "POST", body: "{}" })
      .then((data) => {
        renderHome(data);
        navigate("home");
      })
      .catch(() => navigate("home"));
    return;
  }
  navigate("home");
}

els.devicesTabList.addEventListener("click", handleDeviceListClick);
els.myDevicesList.addEventListener("click", handleDeviceListClick);

els.addDeviceBtn.addEventListener("click", () => navigate("search"));
els.reSearchBtn.addEventListener("click", runSearch);
els.searchResults.addEventListener("click", (event) => {
  const card = event.target.closest("[data-connect-port]");
  if (card) connectFromPort(card.dataset.connectPort, card.dataset.deviceType || null);
});

els.meMyDevices.addEventListener("click", () => navigate("my-devices"));
els.meForcedUpgrade.addEventListener("click", () => navigate("firmware"));
els.meLanguage.addEventListener("click", () => navigate("language"));
els.meProfiles?.addEventListener("click", () => navigate("profiles"));
els.meHooks?.addEventListener("click", () => navigate("hooks"));
els.meThemes?.addEventListener("click", () => navigate("themes"));
els.meSettings?.addEventListener("click", () => navigate("settings"));
els.meDev?.addEventListener("click", () => navigate("dev"));
els.meAbout.addEventListener("click", () => navigate("about"));
els.meStatement.addEventListener("click", () => navigate("statement"));

els.langList.addEventListener("click", (event) => {
  const row = event.target.closest("[data-lang]");
  if (!row) return;
  state.draftLang = row.dataset.lang;
  renderLanguages();
});

els.saveLang.addEventListener("click", () => {
  state.savedLang = state.draftLang;
  localStorage.setItem("spacebuds_lang", state.savedLang);
  hydrateIcons();
applyVariantAssets();
applyLanguage(state.savedLang);
  navigate("me");
});

els.stmtTerms.addEventListener("click", () => {
  els.legalTitle.textContent = "oraimo sound Terms of Use";
  els.legalBody.textContent = "Terms of Use apply to oraimo audio companion features. Visit oraimo.com for full terms.";
  els.legalSheet.hidden = false;
});

els.stmtPrivacy.addEventListener("click", () => {
  els.legalTitle.textContent = "oraimo sound Privacy Policy";
  els.legalBody.textContent = "This desktop panel communicates locally with your earbuds over Bluetooth SPP and collects no telemetry.";
  els.legalSheet.hidden = false;
});

els.stmtWithdraw.addEventListener("click", () => {
  els.withdrawSheet.hidden = false;
});

els.cancelWithdraw.addEventListener("click", () => { els.withdrawSheet.hidden = true; });
els.withdrawSheet.addEventListener("click", (e) => {
  if (e.target === els.withdrawSheet) els.withdrawSheet.hidden = true;
});
els.confirmWithdraw.addEventListener("click", async () => {
  els.withdrawSheet.hidden = true;
  localStorage.removeItem("spacebuds_lang");
  state.savedLang = "en";
  applyLanguage("en");
  try {
    renderHome(await api("/api/unbind", { method: "POST", body: "{}" }));
  } catch {
    /* ignore if already closed */
  }
  navigate("devices");
});

els.closeLegal.addEventListener("click", () => { els.legalSheet.hidden = true; });
els.legalSheet.addEventListener("click", (e) => {
  if (e.target === els.legalSheet) els.legalSheet.hidden = true;
});

els.modes.forEach((btn) => {
  btn.addEventListener("click", () => chooseMode(Number(btn.dataset.mode)));
});

els.game.addEventListener("click", toggleGame);
els.spaceSwitch.addEventListener("click", toggleSpace);

els.back.addEventListener("click", () => {
  switch (state.screen) {
    case "edit":
      cancelEditor();
      return;
    case "eq":
    case "keys":
    case "product":
    case "device":
      navigate("home");
      return;
    case "firmware":
      navigate(state.fwOrigin === "me" ? "me" : "home");
      return;
    case "home":
      navigate(state.homeOrigin === "my-devices" ? "my-devices" : "devices");
      return;
    case "search":
      navigate("devices");
      return;
    case "my-devices":
    case "language":
    case "profiles":
    case "hooks":
    case "themes":
    case "settings":
    case "dev":
    case "about":
    case "statement":
      navigate("me");
      return;
    default:
      navigate("devices");
  }
});

els.toEq.addEventListener("click", () => navigate("eq"));
els.toKeys.addEventListener("click", () => navigate("keys"));
els.toFirmware.addEventListener("click", () => navigate("firmware"));
els.toDevice.addEventListener("click", () => navigate("device"));

if (els.headset) {
  els.headset.addEventListener("click", () => navigate("product"));
  els.headset.addEventListener("keydown", (event) => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      navigate("product");
    }
  });
}

if (els.productDots) {
  els.productDots.addEventListener("click", (e) => {
    const dot = e.target.closest("[data-idx]");
    if (dot) setColorIndex(Number(dot.dataset.idx));
  });
}

if (els.productTrack) {
  let trackScrollTimer = null;
  let dragging = false;
  let startX = 0;
  let startScroll = 0;

  els.productTrack.addEventListener("scroll", () => {
    clearTimeout(trackScrollTimer);
    trackScrollTimer = setTimeout(() => {
      const w = els.productTrack.clientWidth;
      if (w <= 0) return;
      const idx = Math.round(els.productTrack.scrollLeft / w);
      if (idx !== state.colorIndex) {
        setColorIndex(idx, true);
      }
    }, 90);
  }, { passive: true });

  els.productTrack.addEventListener("pointerdown", (e) => {
    dragging = true;
    startX = e.clientX;
    startScroll = els.productTrack.scrollLeft;
    els.productTrack.style.scrollSnapType = "none";
  });
  window.addEventListener("pointermove", (e) => {
    if (!dragging) return;
    els.productTrack.scrollLeft = startScroll - (e.clientX - startX);
  });
  window.addEventListener("pointerup", () => {
    if (!dragging) return;
    dragging = false;
    els.productTrack.style.scrollSnapType = "x mandatory";
    const w = els.productTrack.clientWidth;
    if (w > 0) {
      const idx = Math.round(els.productTrack.scrollLeft / w);
      setColorIndex(idx, true);
    }
  });
}

if (els.productPrev) {
  els.productPrev.addEventListener("click", () => {
    if (state.colorIndex > 0) setColorIndex(state.colorIndex - 1, true);
  });
}
if (els.productNext) {
  els.productNext.addEventListener("click", () => {
    const vars = productVariants();
    if (state.colorIndex < vars.length - 1) setColorIndex(state.colorIndex + 1, true);
  });
}
if (els.productPager) {
  let wheelLock = false;
  els.productPager.addEventListener("wheel", (e) => {
    const vars = productVariants();
    if (vars.length <= 1 || wheelLock) return;
    const d = Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.deltaY;
    if (Math.abs(d) < 12) return;
    e.preventDefault();
    wheelLock = true;
    const next = Math.max(0, Math.min(vars.length - 1, state.colorIndex + (d > 0 ? 1 : -1)));
    if (next !== state.colorIndex) setColorIndex(next, true);
    setTimeout(() => { wheelLock = false; }, 220);
  }, { passive: false });
}

if (els.resetEqBtn) {
  els.resetEqBtn.addEventListener("click", () => {
    if (state.busy) return;
    setEditing([0, 0, 0, 0, 0, 0, 0, 0, 0, 0]);
    state.editDirty = true;
    drawEditChart();
    writeEditPreview();
  });
}

if (els.fwRefreshBtn) {
  els.fwRefreshBtn.addEventListener("click", loadFirmware);
}

if (els.deviceRows) {
  els.deviceRows.addEventListener("click", async (event) => {
    const btn = event.target.closest("[data-copy]");
    if (!btn) return;
    try {
      await navigator.clipboard.writeText(btn.dataset.copy);
      btn.textContent = "Copied";
      btn.classList.add("copied");
      setTimeout(() => {
        btn.textContent = "Copy";
        btn.classList.remove("copied");
      }, 1200);
    } catch {
      /* clipboard may be blocked */
    }
  });
}

if (els.fwUpgradeBtn) {
  els.fwUpgradeBtn.addEventListener("click", requestFirmwareUpgrade);
}
if (els.fwCancelBtn) {
  els.fwCancelBtn.addEventListener("click", cancelFirmwareUpgrade);
}
if (els.cancelFwUpgrade) {
  els.cancelFwUpgrade.addEventListener("click", () => { els.fwConfirmSheet.hidden = true; });
}
if (els.closeFwUpgrade) {
  els.closeFwUpgrade.addEventListener("click", () => { els.fwConfirmSheet.hidden = true; });
}
if (els.fwConfirmSheet) {
  els.fwConfirmSheet.addEventListener("click", (e) => {
    if (e.target === els.fwConfirmSheet) els.fwConfirmSheet.hidden = true;
  });
}
if (els.fwAckCheck) {
  els.fwAckCheck.addEventListener("change", syncFwConfirmButtons);
}
if (els.confirmFwUpgrade) {
  els.confirmFwUpgrade.addEventListener("click", () => {
    if (els.fwAckCheck && !els.fwAckCheck.checked) return;
    startFirmwareUpgrade(true, false);
  });
}
if (els.confirmFwUpgradeAudit) {
  els.confirmFwUpgradeAudit.addEventListener("click", () => {
    if (els.fwAckCheck && !els.fwAckCheck.checked) return;
    startFirmwareUpgrade(true, true);
  });
}

if (els.dualSwitch) {
  els.dualSwitch.addEventListener("click", async () => {
    if (state.busy || !state.connected || state.dualDevice === null) return;
    setBusy(true);
    try {
      const res = await api("/api/dual", { method: "POST", body: JSON.stringify({ on: !state.dualDevice }) });
      renderHome(res);
    } catch (err) {
      setBusy(false);
      failure(err, els.status);
      refreshState();
    }
  });
}

if (els.findRow) {
  els.findRow.addEventListener("click", async () => {
    if (state.busy || !state.connected) return;
    state.finding = !state.finding;
    if (els.findState) els.findState.textContent = state.finding ? "Ringing…" : "Off";
    try {
      await api("/api/find", { method: "POST", body: JSON.stringify({ on: state.finding }) });
    } catch (err) {
      state.finding = false;
      if (els.findState) els.findState.textContent = "Off";
      failure(err, els.status);
    }
  });
}

if (els.renameRow) {
  els.renameRow.addEventListener("click", async () => {
    if (!state.connected) return;
    const next = prompt("Enter new Bluetooth device name:", state.product?.name || "");
    if (!next || !next.trim()) return;
    try {
      await api("/api/name", { method: "POST", body: JSON.stringify({ name: next.trim() }) });
      if (els.btNameValue) els.btNameValue.textContent = next.trim();
    } catch (err) {
      failure(err, els.status);
    }
  });
}

els.closeSheet.addEventListener("click", () => { els.sheet.hidden = true; });
els.sheet.addEventListener("click", (e) => {
  if (e.target === els.sheet) els.sheet.hidden = true;
});

els.reconnect.addEventListener("click", async () => {
  els.reconnect.disabled = true;
  setStatus(els.status, "Reconnecting…", null);
  try {
    renderHome(await api("/api/reconnect", { method: "POST", body: "{}" }));
    els.sheet.hidden = true;
    state.fwLoaded = false;
    loadDeviceLite();
  } catch (err) {
    failure(err, els.status);
  } finally {
    els.reconnect.disabled = false;
  }
});

els.eqGrid.addEventListener("click", (event) => {
  const del = event.target.closest("[data-delete]");
  if (del) {
    event.stopPropagation();
    openDelete(Number(del.dataset.delete));
    return;
  }
  const preset = event.target.closest(".preset");
  if (!preset) return;
  if (preset.id === "createEq") {
    openEditor();
    return;
  }
  if (preset.dataset.custom) {
    applyCustom(Number(preset.dataset.custom));
    return;
  }
  if (preset.dataset.mode) applyPreset(Number(preset.dataset.mode));
});

let pressTimer = null;
let pressedTile = null;
els.eqGrid.addEventListener("pointerdown", (event) => {
  const preset = event.target.closest(".preset[data-custom]");
  if (!preset) return;
  pressedTile = preset;
  pressTimer = setTimeout(() => preset.classList.add("reveal"), 550);
});
function endPress() {
  clearTimeout(pressTimer);
  if (pressedTile) setTimeout(() => pressedTile.classList.remove("reveal"), 2500);
  pressedTile = null;
}
els.eqGrid.addEventListener("pointerup", endPress);
els.eqGrid.addEventListener("pointercancel", endPress);
els.eqGrid.addEventListener("pointerleave", endPress);

els.eqGrid.addEventListener("keydown", (event) => {
  const del = event.target.closest("[data-delete]");
  if (del && (event.key === "Enter" || event.key === " ")) {
    event.preventDefault();
    openDelete(Number(del.dataset.delete));
  }
});

if (els.exclusiveGrid) {
  els.exclusiveGrid.addEventListener("click", (event) => {
    const preset = event.target.closest(".preset");
    if (!preset) return;
    if (preset.dataset.mode) applyPreset(Number(preset.dataset.mode));
    else if (preset.dataset.exclusive) applyExclusive(preset.dataset.exclusive);
  });
}

if (els.premiumBanner) {
  els.premiumBanner.addEventListener("click", () => applyPreset(7));
}

els.saveEq.addEventListener("click", saveCustom);

els.tabLeft.addEventListener("click", () => {
  if (state.ear === 1) return;
  state.ear = 1;
  renderKeys();
});
els.tabRight.addEventListener("click", () => {
  if (state.ear === 2) return;
  state.ear = 2;
  renderKeys();
});

els.keyPicker.addEventListener("click", openKeyModes);

els.actionSheet.addEventListener("click", (e) => {
  if (e.target === els.actionSheet) els.actionSheet.hidden = true;
});
els.actionList.addEventListener("scroll", updatePickerFocus, { passive: true });
els.actionList.addEventListener("click", (event) => {
  const item = event.target.closest(".picker-item");
  if (item) chooseKeyMode(Number(item.dataset.mode));
});

els.cancelDelete.addEventListener("click", () => { els.deleteSheet.hidden = true; });
els.deleteSheet.addEventListener("click", (e) => {
  if (e.target === els.deleteSheet) els.deleteSheet.hidden = true;
});
els.confirmDelete.addEventListener("click", deleteCustom);

els.toGuide.addEventListener("click", () => {
  window.open(GUIDE_URL, "_blank", "noopener");
});
els.unbind.addEventListener("click", () => {
  if (state.busy) return;
  els.unbindSheet.hidden = false;
});
els.cancelUnbind.addEventListener("click", () => { els.unbindSheet.hidden = true; });
els.unbindSheet.addEventListener("click", (e) => {
  if (e.target === els.unbindSheet) els.unbindSheet.hidden = true;
});
els.confirmUnbind.addEventListener("click", unbindDevice);

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    if (!els.sheet.hidden) els.sheet.hidden = true;
    else if (!els.actionSheet.hidden) els.actionSheet.hidden = true;
    else if (!els.deleteSheet.hidden) els.deleteSheet.hidden = true;
    else if (!els.unbindSheet.hidden) els.unbindSheet.hidden = true;
    else if (!els.withdrawSheet.hidden) els.withdrawSheet.hidden = true;
    else if (!els.fwConfirmSheet?.hidden) els.fwConfirmSheet.hidden = true;
    else if (!els.legalSheet.hidden) els.legalSheet.hidden = true;
    else if (!ROOT_TABS.has(state.screen) && !els.back.hidden) els.back.click();
    return;
  }

  // Ctrl+S / Cmd+S quick-save on Edit EQ and Language screens
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
    if (state.screen === "edit" && !els.saveEq.hidden && !els.saveEq.disabled) {
      e.preventDefault();
      saveCustom();
    } else if (state.screen === "language" && !els.saveLang.hidden && !els.saveLang.disabled) {
      e.preventDefault();
      els.saveLang.click();
    }
    return;
  }

  // Ignore arrow navigation while typing or inside modals
  const tag = document.activeElement?.tagName;
  if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
  if (!els.sheet.hidden || !els.actionSheet.hidden || !els.fwConfirmSheet?.hidden) return;

  if (state.screen === "product") {
    const vars = productVariants();
    if (e.key === "ArrowLeft" && state.colorIndex > 0) {
      e.preventDefault();
      setColorIndex(state.colorIndex - 1, true);
    } else if (e.key === "ArrowRight" && state.colorIndex < vars.length - 1) {
      e.preventDefault();
      setColorIndex(state.colorIndex + 1, true);
    }
  } else if (state.screen === "keys") {
    if (e.key === "ArrowLeft" && state.ear !== 1 && !state.busy) {
      e.preventDefault();
      state.ear = 1;
      renderKeys();
    } else if (e.key === "ArrowRight" && state.ear !== 2 && !state.busy) {
      e.preventDefault();
      state.ear = 2;
      renderKeys();
    }
  }
});

document.addEventListener("visibilitychange", () => {
  if (!document.hidden) {
    if (["home", "devices", "my-devices"].includes(state.screen)) refreshState();
    else if (state.screen === "eq") loadEq();
  }
});

window.addEventListener("resize", positionThumbs);

/* ------------------------------------------------------------------ */
/* image resilience: blur-up + fallback placeholder                    */
/* ------------------------------------------------------------------ */

const BROKEN_IMAGE_SRC =
  "data:image/svg+xml," +
  encodeURIComponent(
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120">' +
      '<rect width="120" height="120" rx="20" fill="#292f33"/>' +
      '<g fill="none" stroke="#82e600" stroke-width="4" stroke-linecap="round" stroke-linejoin="round">' +
      '<path d="M36 74V50a24 24 0 0 1 48 0v24"/>' +
      '<rect x="28" y="66" width="16" height="24" rx="8" fill="#292f33"/>' +
      '<rect x="76" y="66" width="16" height="24" rx="8" fill="#292f33"/>' +
      "</g></svg>"
  );

function markImageLoaded(img) {
  if (!(img instanceof HTMLImageElement)) return;
  if (img.dataset.blur === "error" || img.dataset.broken === "1") return;
  img.dataset.blur = "loaded";
}

function markImageBroken(img) {
  if (!(img instanceof HTMLImageElement)) return;
  if (img.dataset.broken === "1") {
    img.dataset.blur = "error";
    return;
  }
  const fallback = img.getAttribute("data-fallback");
  if (fallback && img.dataset.fallbackTried !== "1") {
    img.dataset.fallbackTried = "1";
    img.dataset.blur = "loading";
    img.src = fallback;
    return;
  }
  img.dataset.broken = "1";
  img.dataset.blur = "error";
  if (img.getAttribute("src") !== BROKEN_IMAGE_SRC) img.src = BROKEN_IMAGE_SRC;
}

function wireImage(img) {
  if (!(img instanceof HTMLImageElement)) return;
  if (!img.classList.contains("blur-up") && !img.hasAttribute("data-blur")) return;
  if (img.dataset.blurWired !== "1") {
    img.dataset.blurWired = "1";
    if (!img.dataset.blur) img.dataset.blur = "loading";
  }
  if (img.complete) {
    if (img.naturalWidth > 0) markImageLoaded(img);
    else markImageBroken(img);
  }
}

function wireImages(root = document) {
  if (!root) return;
  if (root instanceof HTMLImageElement) {
    wireImage(root);
    return;
  }
  if (typeof root.querySelectorAll !== "function") return;
  for (const img of root.querySelectorAll("img.blur-up, img[data-blur]")) wireImage(img);
}

function installImageResilience() {
  // Capture phase catches load/error for images inserted after boot too.
  document.addEventListener(
    "load",
    (e) => {
      if (e.target instanceof HTMLImageElement) markImageLoaded(e.target);
    },
    true
  );
  document.addEventListener(
    "error",
    (e) => {
      if (e.target instanceof HTMLImageElement) markImageBroken(e.target);
    },
    true
  );
  if (typeof MutationObserver === "function") {
    const mo = new MutationObserver((records) => {
      for (const rec of records) {
        if (rec.type === "attributes" && rec.target instanceof HTMLImageElement) {
          const img = rec.target;
          if (!img.classList.contains("blur-up") && !img.hasAttribute("data-blur")) continue;
          if (img.getAttribute("src") === BROKEN_IMAGE_SRC || img.dataset.broken === "1") continue;
          img.dataset.blur = "loading";
          if (img.complete) {
            if (img.naturalWidth > 0) markImageLoaded(img);
            else markImageBroken(img);
          }
        } else if (rec.type === "childList") {
          for (const node of rec.addedNodes) {
            if (node instanceof HTMLImageElement) wireImage(node);
            else if (node instanceof Element) wireImages(node);
          }
        }
      }
    });
    mo.observe(document.documentElement, {
      subtree: true,
      childList: true,
      attributes: true,
      attributeFilter: ["src"],
    });
  }
  wireImages(document);
}

function initStep(label, fn) {
  try {
    return fn();
  } catch (err) {
    console.error(`[oraimo] init step failed (${label})`, err);
    return undefined;
  }
}

async function loadAppVersion() {
  try {
    const info = await api("/api/version");
    if (info && info.version && els.aboutVersion) {
      const ch = info.channel ? ` (${info.channel[0].toUpperCase()}${info.channel.slice(1)})` : "";
      els.aboutVersion.textContent = `OSD v${info.version}${ch}`;
    }
    if (info && info.apk_compat_version && els.aboutCompat) {
      els.aboutCompat.textContent = `Protocol compatibility: oraimo sound V${info.apk_compat_version}`;
    }
  } catch {
    /* keep static fallback text */
  }
}

let pollIntervalMs = 2500;
function setPollInterval(ms) {
  const clamped = Math.max(1000, Math.min(15000, Math.round(Number(ms) || 2500)));
  if (clamped === pollIntervalMs && pollTimer) return clamped;
  pollIntervalMs = clamped;
  clearInterval(pollTimer);
  pollTimer = setInterval(() => initStep("poll", refreshState), pollIntervalMs);
  return clamped;
}

window.navigate = navigate;
window.setPollInterval = setPollInterval;
initStep("image resilience", installImageResilience);
initStep("icons", hydrateIcons);
initStep("variant assets", applyVariantAssets);
initStep("language", () => applyLanguage(state.savedLang));
initStep("sliders", buildSliders);
initStep("version", loadAppVersion);
initStep("route", () => activate(routeFromHash()));
pollTimer = setInterval(() => initStep("poll", refreshState), pollIntervalMs);
window.addEventListener("beforeunload", () => clearInterval(pollTimer));

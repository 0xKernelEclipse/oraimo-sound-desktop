/* Studio module: Desktop Settings, Themes & Community Sharing,
 * Smart Profiles, Hooks & Events Automation, and Developer Mode.
 */
(() => {
  const $ = (id) => document.getElementById(id);

  let activeThemeId = "oraimo-legacy";
  let allThemes = [];
  const APP_ICONS = [
    {
      id: "oraimo-official",
      name: "oraimo Official (Default)",
      desc: "Original oraimo Sound app icon",
      src: "icons-app/oraimo-official.png",
      favicon: "icons-app/oraimo-official.png",
      type: "image/png",
    },
    {
      id: "osd-pill",
      name: "OSD Monoline Pill",
      desc: "Lime capsule O with dot and clean SD strokes",
      src: "icons-app/osd-pill.svg",
      favicon: "icons-app/osd-pill.svg",
      type: "image/svg+xml",
    },
    {
      id: "osd-earbud",
      name: "OSD Earbud Stem",
      desc: "Minimalist earbud profile forms the O",
      src: "icons-app/osd-earbud.svg",
      favicon: "icons-app/osd-earbud.svg",
      type: "image/svg+xml",
    },
    {
      id: "osd-wave",
      name: "OSD Soundwave",
      desc: "Open circular O with acoustic wave bars",
      src: "icons-app/osd-wave.svg",
      favicon: "icons-app/osd-wave.svg",
      type: "image/svg+xml",
    },
    {
      id: "osd-stencil",
      name: "OSD Stencil + LED",
      desc: "Silk-screen monoline OSD with lime LED",
      src: "icons-app/osd-stencil.svg",
      favicon: "icons-app/osd-stencil.svg",
      type: "image/svg+xml",
    },
    {
      id: "osd-ring",
      name: "OSD Ring Emblem",
      desc: "Compact lime ring framing SD inside",
      src: "icons-app/osd-ring.svg",
      favicon: "icons-app/osd-ring.svg",
      type: "image/svg+xml",
    },
    {
      id: "osd-lime",
      name: "OSD Lime Inverted",
      desc: "High-contrast lime tile with dark OSD",
      src: "icons-app/osd-lime.svg",
      favicon: "icons-app/osd-lime.svg",
      type: "image/svg+xml",
    },
  ];
  let activeAppIconId = "oraimo-official";
  let devTab = "packets";
  let devPktsPaused = false;
  let devModeEnabled = true;
  let devPollTimer = null;
  let devPollInFlight = false;
  let devLastPktId = 0;

  function esc(value) {
    return String(value ?? "").replace(/[&<>"']/g, (ch) => ({
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#39;",
    }[ch]));
  }

  function safeColor(value, fallback) {
    const s = String(value ?? "").trim();
    return /^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$/.test(s) ? s : fallback;
  }

  function safeRgb(value, fallback) {
    const s = String(value ?? "").trim();
    if (!/^\d{1,3}\s*,\s*\d{1,3}\s*,\s*\d{1,3}$/.test(s)) return fallback;
    const nums = s.split(",").map((n) => Number(n.trim()));
    if (nums.some((n) => !Number.isInteger(n) || n < 0 || n > 255)) return fallback;
    return nums.join(", ");
  }

  function setMsg(id, text, bad = false) {
    const el = $(id);
    if (!el) return;
    el.textContent = text || "";
    if (bad) el.dataset.tone = "bad";
    else delete el.dataset.tone;
  }

  function hexToRgb(hex) {
    const s = String(hex || "").trim().replace(/^#/, "");
    if (s.length !== 6) return "130, 230, 0";
    const r = parseInt(s.slice(0, 2), 16);
    const g = parseInt(s.slice(2, 4), 16);
    const b = parseInt(s.slice(4, 6), 16);
    if ([r, g, b].some(Number.isNaN)) return "130, 230, 0";
    return `${r}, ${g}, ${b}`;
  }

  function applyThemeVars(theme, cache = true) {
    if (!theme || !theme.vars) return;
    const v = theme.vars;
    const root = document.documentElement.style;
    const colorVars = {
      bg_top: "--bg-top",
      bg_mid: "--bg-mid",
      bg_bottom: "--bg-bottom",
      card: "--card",
      surface: "--surface",
      accent: "--accent",
      accent_text: "--accent-text",
      text: "--text",
      muted: "--muted",
      divider: "--divider",
      danger: "--danger",
    };
    for (const [key, cssVar] of Object.entries(colorVars)) {
      if (v[key]) root.setProperty(cssVar, safeColor(v[key], "#000000"));
    }
    const accent = safeColor(v.accent, "#82e600");
    root.setProperty("--glow-rgb", safeRgb(v.glow_rgb, hexToRgb(accent)));
    if (!cache) return;
    try {
      localStorage.setItem("oraimo_theme_cache", JSON.stringify(theme));
    } catch {}
  }

  // Apply cached theme immediately before first async fetch to avoid flash
  try {
    const cached = JSON.parse(localStorage.getItem("oraimo_theme_cache") || "null");
    if (cached && cached.vars) applyThemeVars(cached);
  } catch {}

  async function req(path, options = {}) {
    const res = await fetch(path, {
      cache: "no-store",
      ...options,
      headers: options.body ? { "Content-Type": "application/json" } : undefined,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `Request failed (${res.status})`);
    return data;
  }

  // ------------------------------------------------------------------
  // Themes & Community Sharing
  // ------------------------------------------------------------------

  function applyAppIcon(id, cache = true) {
    const icon = APP_ICONS.find((item) => item.id === id) || APP_ICONS[0];
    activeAppIconId = icon.id;
    const fav = $("appFavicon");
    const favPng = $("appFaviconPng");
    const apple = $("appAppleIcon");
    const aboutLogo = $("aboutLogo");
    if (fav) {
      fav.href = icon.favicon;
      fav.type = icon.type;
    }
    if (favPng) {
      favPng.href = icon.id === "oraimo-official" ? "favicon-32x32.png" : `icons-app/${icon.id}.png`;
    }
    if (apple) {
      apple.href = icon.id === "oraimo-official" ? "apple-touch-icon.png" : `icons-app/${icon.id}.png`;
    }
    if (aboutLogo) {
      aboutLogo.src = icon.src;
    }
    if (cache) {
      try { localStorage.setItem("osd_app_icon", icon.id); } catch {}
    }
  }

  function renderAppIcons() {
    const grid = $("appIconGrid");
    if (!grid) return;
    grid.innerHTML = APP_ICONS.map((icon) => {
      const active = icon.id === activeAppIconId ? "1" : "0";
      return `
        <div class="app-icon-card" data-active="${active}" data-app-icon-card="${esc(icon.id)}">
          <div class="app-icon-preview">
            <img src="${esc(icon.src)}" alt="${esc(icon.name)}" width="40" height="40">
          </div>
          <b>${esc(icon.name)}</b>
          <small>${esc(icon.desc)}</small>
          <button class="studio-btn sm ${active === "1" ? "solid" : ""}" type="button" data-select-icon="${esc(icon.id)}">
            ${active === "1" ? "Active" : "Use Icon"}
          </button>
        </div>`;
    }).join("");
  }

  async function selectAppIcon(id) {
    applyAppIcon(id, true);
    renderAppIcons();
    try {
      await req("/api/settings", { method: "POST", body: JSON.stringify({ app_icon: activeAppIconId }) });
      const chosen = APP_ICONS.find((i) => i.id === activeAppIconId);
      setMsg("themesStatus", `App icon set to: ${chosen ? chosen.name : activeAppIconId}`);
    } catch (err) {
      setMsg("themesStatus", err.message, true);
    }
  }

  async function loadThemes() {
    try {
      const [data, sRes] = await Promise.all([req("/api/themes"), req("/api/settings")]);
      allThemes = data.themes || [];
      activeThemeId = data.active || "oraimo-legacy";
      const cur = allThemes.find((t) => t.id === activeThemeId) || allThemes[0];
      if (cur) applyThemeVars(cur);
      const savedIcon = (sRes && sRes.settings && sRes.settings.app_icon) || "oraimo-official";
      applyAppIcon(savedIcon, true);
      if (sRes && sRes.settings) {
        if (typeof window.setPollInterval === "function" && sRes.settings.poll_interval_ms) {
          window.setPollInterval(sRes.settings.poll_interval_ms);
        }
        const devEnabled = sRes.settings.dev_mode !== false;
        devModeEnabled = devEnabled;
        const devRow = $("meDev");
        if (devRow) devRow.hidden = !devEnabled;
        if (!devEnabled) {
          clearInterval(devPollTimer);
          devPollTimer = null;
        }
      }
      renderThemes();
      renderAppIcons();
      renderSettingsThemeSelect();
    } catch (err) {
      setMsg("themesStatus", err.message, true);
    }
  }

  function renderSettingsThemeSelect() {
    const sel = $("settingsThemeSelect");
    const lbl = $("settingsThemeName");
    if (!sel) return;
    sel.innerHTML = allThemes.map((t) =>
      `<option value="${esc(t.id)}" ${t.id === activeThemeId ? "selected" : ""}>${esc(t.name)}</option>`
    ).join("");
    const cur = allThemes.find((t) => t.id === activeThemeId);
    if (lbl) lbl.textContent = cur ? `${cur.name} · ${cur.author}` : activeThemeId;
  }

  function renderThemes() {
    const grid = $("themeGrid");
    if (!grid) return;
    grid.innerHTML = allThemes.map((t) => {
      const v = t.vars || {};
      const active = t.id === activeThemeId ? "1" : "0";
      const tid = esc(t.id);
      const bgTop = safeColor(v.bg_top, "#2a2e34");
      const card = safeColor(v.card, "#292f33");
      const accent = safeColor(v.accent, "#82e600");
      const danger = safeColor(v.danger, "#ed3e52");
      return `
        <div class="theme-card" data-active="${active}" data-theme-id="${tid}">
          <div class="theme-swatches">
            <span class="theme-swatch" style="background:${bgTop}"></span>
            <span class="theme-swatch" style="background:${card}"></span>
            <span class="theme-swatch" style="background:${accent}"></span>
            <span class="theme-swatch" style="background:${danger}"></span>
          </div>
          <b>${esc(t.name)}${t.id === "oraimo-legacy" ? " (Default)" : ""}</b>
          <small>${esc(t.description || t.author || "")}</small>
          <div class="theme-actions">
            <button class="studio-btn sm ${active === "1" ? "solid" : ""}" type="button" data-apply-theme="${tid}">
              ${active === "1" ? "Active" : "Apply"}
            </button>
            <button class="studio-btn sm muted" type="button" data-export-theme="${tid}">Share</button>
            ${t.builtin ? "" : `<button class="studio-btn sm danger" type="button" data-del-theme="${tid}">Delete</button>`}
          </div>
        </div>`;
    }).join("");
  }

  async function selectTheme(id) {
    try {
      const data = await req("/api/themes", {
        method: "POST",
        body: JSON.stringify({ theme_id: id }),
      });
      allThemes = data.themes || allThemes;
      activeThemeId = data.active || id;
      const cur = allThemes.find((t) => t.id === activeThemeId);
      if (cur) applyThemeVars(cur);
      renderThemes();
      renderSettingsThemeSelect();
      setMsg("themesStatus", `Applied theme: ${cur ? cur.name : id}`);
      setMsg("settingsStatus", `Theme set to ${cur ? cur.name : id}`);
    } catch (err) {
      setMsg("themesStatus", err.message, true);
    }
  }

  async function exportTheme(id) {
    try {
      const data = await req("/api/themes/export", {
        method: "POST",
        body: JSON.stringify({ id }),
      });
      if ($("themeShareText")) $("themeShareText").value = data.code;
      setMsg("themesStatus", `Exported "${data.theme.name}" share code below.`);
      return data;
    } catch (err) {
      setMsg("themesStatus", err.message, true);
      return null;
    }
  }

  function buildThemeFromInputs() {
    const accent = $("tcAccent")?.value || "#82e600";
    return {
      name: $("themeNameIn")?.value.trim() || "Custom Theme",
      author: $("themeAuthorIn")?.value.trim() || "Community",
      description: "Custom community theme",
      vars: {
        bg_top: $("tcBgTop")?.value || "#2a2e34",
        bg_mid: $("tcBgMid")?.value || "#191d20",
        bg_bottom: $("tcBgBot")?.value || "#070708",
        card: $("tcCard")?.value || "#292f33",
        surface: $("tcSurface")?.value || "#1d2123",
        accent,
        accent_text: "#101010",
        text: $("tcText")?.value || "#ffffff",
        muted: "#8a9298",
        divider: "#4a5258",
        danger: $("tcDanger")?.value || "#ed3e52",
        glow_rgb: hexToRgb(accent),
      },
    };
  }

  // ------------------------------------------------------------------
  // Desktop Settings
  // ------------------------------------------------------------------

  async function loadSettings() {
    try {
      const [sRes, tRes] = await Promise.all([req("/api/settings"), req("/api/themes")]);
      const s = sRes.settings || {};
      allThemes = tRes.themes || [];
      activeThemeId = tRes.active || s.theme_id || "oraimo-legacy";
      renderSettingsThemeSelect();
      if ($("settingsHooksSwitch")) $("settingsHooksSwitch").setAttribute("aria-checked", String(s.hooks_enabled !== false));
      if ($("settingsDevSwitch")) $("settingsDevSwitch").setAttribute("aria-checked", String(s.dev_mode !== false));
      if ($("settingsPollSelect")) $("settingsPollSelect").value = String(s.poll_interval_ms || 2500);
      const devEnabled = s.dev_mode !== false;
      devModeEnabled = devEnabled;
      const devRow = $("meDev");
      if (devRow) devRow.hidden = !devEnabled;
      setMsg("settingsStatus", "");
    } catch (err) {
      setMsg("settingsStatus", err.message, true);
    }
  }

  async function updateSettings(patch) {
    try {
      await req("/api/settings", { method: "POST", body: JSON.stringify(patch) });
      setMsg("settingsStatus", "Settings saved.");
    } catch (err) {
      setMsg("settingsStatus", err.message, true);
    }
  }

  // ------------------------------------------------------------------
  // Smart Profiles
  // ------------------------------------------------------------------

  const ANC_SHORT = { 0: "ANC Off", 1: "ANC On", 2: "Transparency" };
  const EQ_SHORT = { 1: "Standard", 2: "HavyBass™", 3: "Rock", 4: "Jazz", 5: "Vocal", 6: "Custom", 7: "Tahsan", 8: "Game" };

  async function loadProfiles() {
    try {
      const data = await req("/api/profiles");
      const grid = $("profileGrid");
      if (!grid) return;
      grid.innerHTML = (data.profiles || []).map((p) => {
        const tags = [];
        if (p.anc in ANC_SHORT) tags.push(ANC_SHORT[p.anc]);
        if (p.eq_mode in EQ_SHORT) tags.push(EQ_SHORT[p.eq_mode]);
        if (p.game === true) tags.push("Game ON");
        if (p.space === true) tags.push("Sound360");
        return `
          <div class="profile-card">
            <div class="profile-card-title">
              <b>${esc(p.name)}</b>
              ${p.builtin ? `<span class="profile-tag">Built-in</span>` : ""}
            </div>
            <div class="profile-tags">${tags.map((t) => `<span class="profile-tag">${esc(t)}</span>`).join("")}</div>
            <div class="theme-actions">
              <button class="studio-btn sm solid" type="button" data-apply-prof="${esc(p.id)}">Apply</button>
              ${p.builtin ? "" : `<button class="studio-btn sm danger" type="button" data-del-prof="${esc(p.id)}">Delete</button>`}
            </div>
          </div>`;
      }).join("");
      setMsg("profilesStatus", "");
    } catch (err) {
      setMsg("profilesStatus", err.message, true);
    }
  }

  // ------------------------------------------------------------------
  // Hooks & Events
  // ------------------------------------------------------------------

  async function loadHooks() {
    try {
      const data = await req("/api/hooks");
      if ($("hooksMasterSwitch")) $("hooksMasterSwitch").setAttribute("aria-checked", String(data.enabled !== false));
      const list = $("hooksList");
      if (list) {
        list.innerHTML = (data.hooks || []).map((h) => `
          <div class="hook-item">
            <div class="hook-meta">
              <b>${esc(h.name)}</b>
              <small>WHEN <code>${esc(h.trigger)}</code>${h.trigger_value !== "" && h.trigger_value != null ? ` (${esc(h.trigger_value)})` : ""}
                ${h.condition && h.condition !== "none" ? ` · IF <code>${esc(h.condition)}=${esc(h.condition_value)}</code>` : ""}
                · THEN <code>${esc(h.action)}=${esc(h.action_value)}</code>${h.last_run ? ` · Last: ${esc(h.last_run)}` : ""}</small>
            </div>
            <div class="hook-controls">
              <button class="switch" type="button" role="switch" aria-checked="${Boolean(h.enabled)}" data-toggle-hook="${esc(h.id)}" aria-label="Toggle ${esc(h.name)}"></button>
              <button class="studio-btn sm" type="button" data-run-hook="${esc(h.id)}">Run</button>
              <button class="studio-btn sm danger" type="button" data-del-hook="${esc(h.id)}">Del</button>
            </div>
          </div>`).join("") || `<p class="studio-sub">No hooks configured yet.</p>`;
      }
      renderHookLogs(data.logs || []);
    } catch (err) {
      setMsg("hooksStatus", err.message, true);
    }
  }

  function renderHookLogs(logs) {
    const pre = $("hooksLogPre");
    if (!pre) return;
    if (!logs.length) {
      pre.textContent = "No hook executions yet.";
      return;
    }
    pre.textContent = logs.map((l) => `[${l.ts}] ${l.ok ? "OK" : "ERR"} · ${l.hook} (${l.trigger}) → ${l.result}`).join("\n");
  }

  // ------------------------------------------------------------------
  // Developer Mode
  // ------------------------------------------------------------------

  function setDevTab(name) {
    devTab = name;
    for (const btn of document.querySelectorAll(".dev-tab")) {
      btn.setAttribute("aria-selected", String(btn.dataset.devtab === name));
    }
    if ($("devPanelPackets")) $("devPanelPackets").hidden = name !== "packets";
    if ($("devPanelConsole")) $("devPanelConsole").hidden = name !== "console";
    if ($("devPanelDiag")) $("devPanelDiag").hidden = name !== "diag";
    if ($("devPanelBatt")) $("devPanelBatt").hidden = name !== "batt";
    if (name === "diag") loadDevDiag();
    if (name === "batt") loadDevBattery();
    if (name === "packets") pollDevPackets();
  }

  async function pollDevPackets() {
    if (devPktsPaused || devTab !== "packets" || devPollInFlight) return;
    devPollInFlight = true;
    try {
      const data = await req(`/api/dev/packets?since=${devLastPktId}`);
      const rows = data.packets || [];
      if (!rows.length) return;
      const body = $("devPacketBody");
      if (!body) return;
      for (const p of rows) {
        if (p.id <= devLastPktId) continue;
        devLastPktId = p.id;
        const tr = document.createElement("tr");
        tr.innerHTML = `<td>${esc(p.ts)}</td><td class="dir-${esc(p.dir)}">${esc(p.dir)}</td><td>${esc(p.opcode)}</td><td>${esc(p.name)}</td><td>${esc(p.hex)}</td>`;
        body.prepend(tr);
      }
      while (body.children.length > 150) body.lastChild.remove();
    } catch {} finally {
      devPollInFlight = false;
    }
  }

  async function loadDevDiag() {
    try {
      const data = await req("/api/dev/diagnostics");
      if ($("devDiagPre")) $("devDiagPre").textContent = JSON.stringify(data, null, 2);
    } catch (err) {
      if ($("devDiagPre")) $("devDiagPre").textContent = err.message;
    }
  }

  async function loadDevBattery() {
    try {
      const data = await req("/api/battery/intelligence");
      const parts = [];
      if (data.imbalance != null) parts.push(`L/R imbalance: ${data.imbalance}%`);
      if (data.drain_per_hour != null) parts.push(`Drain rate: ${data.drain_per_hour}%/hr`);
      if (data.est_hours_left != null) parts.push(`Est. remaining: ~${data.est_hours_left} hr`);
      if ($("devBattSummary")) {
        $("devBattSummary").textContent = parts.length ? parts.join(" · ") : "Collecting battery samples (leave earbuds connected to compute drain rate).";
      }
      if ($("devBattPre")) $("devBattPre").textContent = JSON.stringify(data.samples || [], null, 2);
    } catch (err) {
      if ($("devBattPre")) $("devBattPre").textContent = err.message;
    }
  }

  // ------------------------------------------------------------------
  // Event bindings
  // ------------------------------------------------------------------

  function bindAll() {
    $("openThemesBtn")?.addEventListener("click", () => window.navigate?.("themes"));
    $("settingsThemeSelect")?.addEventListener("change", (e) => selectTheme(e.target.value));
    $("settingsHooksSwitch")?.addEventListener("click", async (e) => {
      const next = e.currentTarget.getAttribute("aria-checked") !== "true";
      e.currentTarget.setAttribute("aria-checked", String(next));
      await updateSettings({ hooks_enabled: next });
    });
    $("settingsDevSwitch")?.addEventListener("click", async (e) => {
      const next = e.currentTarget.getAttribute("aria-checked") !== "true";
      e.currentTarget.setAttribute("aria-checked", String(next));
      devModeEnabled = next;
      const devRow = $("meDev");
      if (devRow) devRow.hidden = !next;
      if (!next) {
        clearInterval(devPollTimer);
        devPollTimer = null;
      }
      await updateSettings({ dev_mode: next });
    });
    $("settingsPollSelect")?.addEventListener("change", (e) => {
      const ms = Number(e.target.value);
      if (typeof window.setPollInterval === "function") window.setPollInterval(ms);
      updateSettings({ poll_interval_ms: ms });
    });

    $("appIconGrid")?.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-select-icon]");
      if (btn) selectAppIcon(btn.dataset.selectIcon);
    });

    $("themeGrid")?.addEventListener("click", async (e) => {
      const applyBtn = e.target.closest("[data-apply-theme]");
      if (applyBtn) return selectTheme(applyBtn.dataset.applyTheme);
      const expBtn = e.target.closest("[data-export-theme]");
      if (expBtn) return exportTheme(expBtn.dataset.exportTheme);
      const delBtn = e.target.closest("[data-del-theme]");
      if (delBtn) {
        try {
          await req("/api/themes/delete", { method: "POST", body: JSON.stringify({ id: delBtn.dataset.delTheme }) });
          await loadThemes();
          setMsg("themesStatus", "Custom theme deleted.");
        } catch (err) { setMsg("themesStatus", err.message, true); }
      }
    });

    $("previewCustomThemeBtn")?.addEventListener("click", () => {
      applyThemeVars(buildThemeFromInputs(), false);
      setMsg("themesStatus", "Previewing unsaved theme (click Save & Apply to persist).");
    });

    $("saveCustomThemeBtn")?.addEventListener("click", async () => {
      try {
        const res = await req("/api/themes", { method: "POST", body: JSON.stringify(buildThemeFromInputs()) });
        await selectTheme(res.theme.id);
      } catch (err) { setMsg("themesStatus", err.message, true); }
    });

    $("exportActiveThemeBtn")?.addEventListener("click", () => exportTheme(activeThemeId));

    $("copyShareCodeBtn")?.addEventListener("click", async () => {
      let text = $("themeShareText")?.value.trim();
      if (!text) {
        const exp = await exportTheme(activeThemeId);
        text = exp?.code || "";
      }
      if (!text) return;
      try {
        await navigator.clipboard.writeText(text);
        setMsg("themesStatus", "Share code copied to clipboard!");
      } catch {
        setMsg("themesStatus", "Copy from the text box above.");
      }
    });

    $("downloadThemeJsonBtn")?.addEventListener("click", async () => {
      const exp = await exportTheme(activeThemeId);
      if (!exp) return;
      const blob = new Blob([exp.json], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${exp.theme.id || "theme"}.json`;
      a.click();
      URL.revokeObjectURL(url);
    });

    $("importThemeBtn")?.addEventListener("click", async () => {
      const code = $("themeShareText")?.value.trim() || "";
      if (!code) return setMsg("themesStatus", "Paste a share code or JSON first.", true);
      try {
        const data = await req("/api/themes/import", { method: "POST", body: JSON.stringify({ code }) });
        allThemes = data.themes || allThemes;
        activeThemeId = data.active;
        applyThemeVars(data.theme);
        renderThemes();
        renderSettingsThemeSelect();
        setMsg("themesStatus", `Imported & applied "${data.theme.name}"!`);
      } catch (err) { setMsg("themesStatus", err.message, true); }
    });

    $("profileGrid")?.addEventListener("click", async (e) => {
      const applyBtn = e.target.closest("[data-apply-prof]");
      if (applyBtn) {
        setMsg("profilesStatus", "Applying profile…");
        try {
          const res = await req("/api/profiles/apply", { method: "POST", body: JSON.stringify({ id: applyBtn.dataset.applyProf }) });
          setMsg("profilesStatus", `Applied "${res.profile.name}": ${(res.applied || []).join(", ")}`);
        } catch (err) { setMsg("profilesStatus", err.message, true); }
        return;
      }
      const delBtn = e.target.closest("[data-del-prof]");
      if (delBtn) {
        try {
          await req("/api/profiles/delete", { method: "POST", body: JSON.stringify({ id: delBtn.dataset.delProf }) });
          loadProfiles();
        } catch (err) { setMsg("profilesStatus", err.message, true); }
      }
    });

    $("saveProfileBtn")?.addEventListener("click", async () => {
      try {
        await req("/api/profiles", {
          method: "POST",
          body: JSON.stringify({
            name: $("profNameIn")?.value.trim() || "Custom Profile",
            anc: Number($("profAncIn")?.value),
            eq_mode: Number($("profEqIn")?.value),
            game: Boolean($("profGameIn")?.checked),
            space: Boolean($("profSpaceIn")?.checked),
          }),
        });
        if ($("profNameIn")) $("profNameIn").value = "";
        await loadProfiles();
        setMsg("profilesStatus", "Profile saved.");
      } catch (err) { setMsg("profilesStatus", err.message, true); }
    });

    $("hooksMasterSwitch")?.addEventListener("click", async (e) => {
      const sw = e.currentTarget;
      const next = sw.getAttribute("aria-checked") !== "true";
      sw.setAttribute("aria-checked", String(next));
      try {
        await req("/api/settings", { method: "POST", body: JSON.stringify({ hooks_enabled: next }) });
        setMsg("hooksStatus", next ? "Hooks engine enabled." : "Hooks engine paused.");
      } catch (err) {
        sw.setAttribute("aria-checked", String(!next));
        setMsg("hooksStatus", err.message, true);
      }
    });

    $("hooksList")?.addEventListener("click", async (e) => {
      const tog = e.target.closest("[data-toggle-hook]");
      if (tog) {
        try {
          const data = await req("/api/hooks");
          const h = (data.hooks || []).find((x) => x.id === tog.dataset.toggleHook);
          if (h) {
            h.enabled = tog.getAttribute("aria-checked") !== "true";
            await req("/api/hooks", { method: "POST", body: JSON.stringify(h) });
            loadHooks();
          }
        } catch (err) { setMsg("hooksStatus", err.message, true); }
        return;
      }
      const runBtn = e.target.closest("[data-run-hook]");
      if (runBtn) {
        setMsg("hooksStatus", "Running hook…");
        try {
          const res = await req("/api/hooks/run", { method: "POST", body: JSON.stringify({ id: runBtn.dataset.runHook }) });
          renderHookLogs(res.logs || []);
          setMsg("hooksStatus", res.ok ? (res.message || "Hook executed.") : (res.error || "Hook failed."), !res.ok);
          loadHooks();
        } catch (err) { setMsg("hooksStatus", err.message, true); }
        return;
      }
      const delBtn = e.target.closest("[data-del-hook]");
      if (delBtn) {
        try {
          await req("/api/hooks/delete", { method: "POST", body: JSON.stringify({ id: delBtn.dataset.delHook }) });
          setMsg("hooksStatus", "");
          loadHooks();
        } catch (err) { setMsg("hooksStatus", err.message, true); }
      }
    });

    $("saveHookBtn")?.addEventListener("click", async () => {
      try {
        await req("/api/hooks", {
          method: "POST",
          body: JSON.stringify({
            name: $("hookNameIn")?.value.trim() || "New Rule",
            enabled: true,
            trigger: $("hookTriggerIn")?.value || "manual",
            trigger_value: $("hookTrigValIn")?.value.trim() || "",
            condition: $("hookCondIn")?.value || "none",
            condition_value: $("hookCondValIn")?.value.trim() || "",
            action: $("hookActionIn")?.value || "notify",
            action_value: $("hookActValIn")?.value.trim() || "",
          }),
        });
        if ($("hookNameIn")) $("hookNameIn").value = "";
        loadHooks();
        setMsg("hooksStatus", "Hook rule saved.");
      } catch (err) { setMsg("hooksStatus", err.message, true); }
    });

    $("clearHookLogsBtn")?.addEventListener("click", async () => {
      try {
        await req("/api/hooks/logs/clear", { method: "POST", body: "{}" });
        renderHookLogs([]);
      } catch (err) { setMsg("hooksStatus", err.message, true); }
    });

    for (const btn of document.querySelectorAll(".dev-tab")) {
      btn.addEventListener("click", () => setDevTab(btn.dataset.devtab));
    }
    $("devPausePktsBtn")?.addEventListener("click", (e) => {
      devPktsPaused = !devPktsPaused;
      e.currentTarget.textContent = devPktsPaused ? "Resume" : "Pause";
    });
    $("devClearPktsBtn")?.addEventListener("click", async () => {
      try {
        await req("/api/dev/packets/clear", { method: "POST", body: "{}" });
        devLastPktId = 0;
        if ($("devPacketBody")) $("devPacketBody").innerHTML = "";
        setMsg("devStatus", "");
      } catch (err) { setMsg("devStatus", err.message, true); }
    });
    $("devSendCmdBtn")?.addEventListener("click", async () => {
      const out = $("devCmdOut");
      if (out) out.textContent = "Sending…";
      try {
        const res = await req("/api/dev/command", {
          method: "POST",
          body: JSON.stringify({
            opcode: $("devOpIn")?.value.trim() || "0x03",
            payload: $("devHexIn")?.value.trim() || "",
          }),
        });
        if (out) out.textContent = JSON.stringify(res, null, 2);
      } catch (err) {
        if (out) out.textContent = `Error: ${err.message}`;
      }
    });
    $("devRefreshDiagBtn")?.addEventListener("click", loadDevDiag);
    $("devRefreshBattBtn")?.addEventListener("click", loadDevBattery);
  }

  window.Studio = {
    onLeave() {
      clearInterval(devPollTimer);
      devPollTimer = null;
    },
    onEnter(screen) {
      clearInterval(devPollTimer);
      devPollTimer = null;
      if (screen === "settings") loadSettings();
      else if (screen === "themes") loadThemes();
      else if (screen === "profiles") loadProfiles();
      else if (screen === "hooks") loadHooks();
      else if (screen === "dev") {
        if (!devModeEnabled) {
          setMsg("devStatus", "Developer Mode is disabled in Settings.", true);
          return;
        }
        setDevTab(devTab);
        devPollTimer = setInterval(pollDevPackets, 1000);
      }
    },
    init() {
      try {
        const cachedIcon = localStorage.getItem("osd_app_icon");
        if (cachedIcon) applyAppIcon(cachedIcon, false);
      } catch {}
      bindAll();
      loadThemes();
      const initial = location.hash.replace(/^#\/?/, "");
      if (["settings", "themes", "profiles", "hooks", "dev"].includes(initial)) {
        window.Studio.onEnter(initial);
      }
    },
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", () => window.Studio.init());
  } else {
    window.Studio.init();
  }
})();

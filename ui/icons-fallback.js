/* Minimal emergency icon set for when icons.js fails to load, parse or execute.
 *
 * Loaded BEFORE icons.js. A healthy icons.js replaces window.Icons with the
 * full vtracer SVGs; if it never gets that far, every Icons.*() call in app.js
 * still returns valid inline SVG instead of throwing "Icons is not defined".
 * Keep this file tiny and dependency-free.
 */
(function () {
  "use strict";
  if (window.Icons) return;

  function ico(inner, cls) {
    return (
      '<svg class="svg-ico ' + (cls || "") + '" viewBox="0 0 24 24" fill="none" ' +
      'stroke="currentColor" stroke-width="2" stroke-linecap="round" ' +
      'stroke-linejoin="round" aria-hidden="true">' + inner + "</svg>"
    );
  }

  function clampPct(pct) {
    const n = Number(pct);
    if (!Number.isFinite(n)) return 0;
    return Math.max(0, Math.min(100, Math.round(n)));
  }

  const fallback = {
    back() {
      return ico('<path d="M15 5l-7 7 7 7" class="back-chev"/>', "svg-back");
    },
    add() {
      return ico('<path d="M12 5v14M5 12h14"/>', "svg-add");
    },
    ble(on) {
      const cls = "svg-ble" + (on ? " is-on" : "");
      return ico(
        '<circle cx="12" cy="12" r="2.4" fill="currentColor" stroke="none"/>' +
          '<path d="M7.5 8.5a6 6 0 0 0 0 7M16.5 8.5a6 6 0 0 1 0 7"/>',
        cls
      );
    },
    earBadge(name, present) {
      const opacity = present ? "1" : ".45";
      return (
        '<svg class="svg-ico svg-ear-badge" viewBox="0 0 24 24" aria-hidden="true" opacity="' +
        opacity +
        '"><circle cx="12" cy="12" r="7" fill="none" stroke="currentColor" stroke-width="2"/>' +
        '<circle cx="12" cy="12" r="2.6" fill="currentColor"/></svg>'
      );
    },
    battery(pct) {
      const p = clampPct(pct);
      const width = Math.round((p / 100) * 12);
      return (
        '<svg class="svg-ico svg-battery" viewBox="0 0 24 24" aria-hidden="true">' +
        '<rect x="2" y="7" width="17" height="10" rx="2.5" fill="none" stroke="currentColor" stroke-width="1.8"/>' +
        '<rect x="20" y="10" width="2" height="4" rx="1" fill="currentColor"/>' +
        (width > 0
          ? '<rect x="4.2" y="9.2" width="' + width + '" height="5.6" rx="1" fill="currentColor"/>'
          : "") +
        "</svg>"
      );
    },
    noise(mode) {
      const n = Number(mode);
      const d = n === 1 ? "M5 12h14M8 8v8M16 8v8" : n === 2 ? "M4 12h16M7 8v8M12 6v12M17 8v8" : "M5 12h14";
      return ico('<path d="' + d + '"/>', "svg-noise");
    },
    eqPreset(name, active) {
      return ico(
        '<path d="M5 7h14M5 12h14M5 17h14"/><circle cx="9" cy="7" r="2" fill="var(--surface, #1d2123)"/>' +
          '<circle cx="15" cy="12" r="2" fill="var(--surface, #1d2123)"/>' +
          '<circle cx="10" cy="17" r="2" fill="var(--surface, #1d2123)"/>',
        "svg-eq-preset" + (active ? " is-on" : "")
      );
    },
    eqCreate() {
      return ico('<circle cx="12" cy="12" r="8"/><path d="M12 8v8M8 12h8"/>', "svg-eq-create");
    },
    eqDelete() {
      return ico('<path d="M6 6l12 12M18 6L6 18"/>', "svg-eq-del");
    },
    eqThumb() {
      return ico('<circle cx="12" cy="12" r="7" fill="currentColor" stroke="none"/>', "svg-eq-thumb");
    },
    gesture() {
      return ico('<circle cx="12" cy="12" r="4" fill="currentColor" stroke="none"/>', "svg-gesture");
    },
    downArrow() {
      return ico('<path d="M5 9l7 7 7-7"/>', "svg-down-arrow");
    },
    rightArrow() {
      return ico('<path d="M9 5l7 7-7 7"/>', "svg-right-arrow");
    },
    trash() {
      return ico(
        '<path d="M5 7h14M10 7V5h4v2M7 7l1 12h8l1-12M10 11v5M14 11v5"/>',
        "svg-trash"
      );
    },
    meIcon(name) {
      return ico(
        '<path d="M5 7h14M5 12h14M5 17h14"/><circle cx="9" cy="7" r="1.8" fill="currentColor"/>' +
          '<circle cx="15" cy="12" r="1.8" fill="currentColor"/>' +
          '<circle cx="11" cy="17" r="1.8" fill="currentColor"/>',
        "me-ico"
      );
    },
    aboutLogo() {
      return (
        '<svg class="svg-ico about-logo-svg" viewBox="0 0 24 24" aria-hidden="true">' +
        '<circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" stroke-width="1.6"/>' +
        '<circle cx="12" cy="8" r="1.4" fill="currentColor"/>' +
        '<path d="M12 11v6" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>'
      );
    },
    spinner() {
      return (
        '<svg class="svg-ico svg-spinner" viewBox="0 0 24 24" aria-hidden="true">' +
        '<circle cx="12" cy="12" r="8" fill="none" stroke="currentColor" stroke-width="2.4" ' +
        'stroke-linecap="round" stroke-dasharray="36 16"/></svg>'
      );
    },
  };

  window.Icons = new Proxy(fallback, {
    get(target, prop) {
      if (prop in target) return target[prop];
      if (typeof prop === "symbol") return undefined;
      // Unknown icon name: keep layout stable with a neutral dot.
      return function () {
        return ico('<circle cx="12" cy="12" r="3" fill="currentColor" stroke="none"/>', "svg-fallback");
      };
    },
  });
  window.__oraimoIconsFallbackLoaded = true;
})();

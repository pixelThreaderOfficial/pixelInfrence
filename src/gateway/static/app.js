(function () {
  "use strict";

  const SESSION_KEY = "gw_session";

  function getSession() {
    try {
      const raw = window.sessionStorage.getItem(SESSION_KEY);
      if (!raw) {
        return null;
      }
      const parsed = JSON.parse(raw);
      return parsed && typeof parsed === "object" ? parsed : null;
    } catch (_err) {
      return null;
    }
  }

  function setSession(session) {
    window.sessionStorage.setItem(SESSION_KEY, JSON.stringify(session));
  }

  function clearSession() {
    window.sessionStorage.removeItem(SESSION_KEY);
  }

  function requireAuth() {
    const session = getSession();
    if (!session || !session.access_token) {
      clearSession();
      window.location.replace("/login");
      return null;
    }
    return session;
  }

  function escapeHtml(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function setStatus(element, message, kind) {
    if (!element) {
      return;
    }
    if (!message) {
      element.textContent = "";
      element.className = "alert hidden";
      return;
    }
    const level = kind || "info";
    element.textContent = message;
    element.className = "alert alert-" + level;
  }

  function renderQrCode(container, qrCodeValue) {
    if (!container) {
      return;
    }
    container.replaceChildren();
    if (!qrCodeValue) {
      return;
    }
    const trimmed = String(qrCodeValue).trim();
    if (trimmed.startsWith("data:image/")) {
      const img = document.createElement("img");
      img.src = trimmed;
      img.alt = "2FA TOTP QR Code";
      container.appendChild(img);
      return;
    }
    if (trimmed.startsWith("<svg") || trimmed.startsWith("<?xml")) {
      const parser = new DOMParser();
      const doc = parser.parseFromString(trimmed, "image/svg+xml");
      const svg = doc.documentElement;
      if (svg && svg.nodeName.toLowerCase() === "svg" && !doc.querySelector("parsererror")) {
        container.appendChild(document.importNode(svg, true));
        return;
      }
    }
    const fallback = document.createElement("span");
    fallback.className = "muted";
    fallback.textContent = "QR code unavailable; enter the manual secret below.";
    container.appendChild(fallback);
  }

  function formatErrorDetail(data, fallbackText) {
    if (!data) {
      return fallbackText;
    }
    if (typeof data.detail === "string" && data.detail) {
      return data.detail;
    }
    if (Array.isArray(data.detail) && data.detail.length > 0) {
      return data.detail
        .map(function (item) {
          return item && item.msg ? item.msg : JSON.stringify(item);
        })
        .join("; ");
    }
    return fallbackText;
  }

  async function apiFetch(path, options) {
    const opts = options || {};
    const headers = new Headers(opts.headers || {});
    if (opts.body !== undefined && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }

    const session = getSession();
    const accessToken = opts.token !== undefined ? opts.token : session && session.access_token;
    const refreshToken =
      opts.refreshToken !== undefined ? opts.refreshToken : session && session.refresh_token;

    if (opts.auth !== false && accessToken) {
      headers.set("Authorization", "Bearer " + accessToken);
    }
    if (opts.auth !== false && refreshToken) {
      headers.set("X-Refresh-Token", refreshToken);
    }

    const fetchOptions = {
      method: opts.method || "GET",
      headers: headers,
    };
    if (opts.body !== undefined) {
      fetchOptions.body = typeof opts.body === "string" ? opts.body : JSON.stringify(opts.body);
    }

    const response = await window.fetch(path, fetchOptions);
    const contentType = response.headers.get("content-type") || "";
    let data = null;
    if (contentType.includes("application/json")) {
      data = await response.json().catch(function () {
        return null;
      });
    } else {
      const text = await response.text().catch(function () {
        return "";
      });
      data = text ? { detail: text } : null;
    }

    if (!response.ok) {
      if ((response.status === 401 || response.status === 403) && opts.redirectOnAuthError !== false) {
        clearSession();
        window.location.replace("/login");
      }
      const err = new Error(formatErrorDetail(data, "Request failed (" + response.status + ")"));
      err.status = response.status;
      err.data = data;
      throw err;
    }

    return data;
  }

  function appendToken(parent, cls, text) {
    if (!text) {
      return;
    }
    if (!cls) {
      parent.appendChild(document.createTextNode(text));
      return;
    }
    const span = document.createElement("span");
    span.className = cls;
    span.textContent = text;
    parent.appendChild(span);
  }

  function highlightLine(lineEl, line, lang) {
    const trimmed = line.trim();
    if (
      (lang === "python" && trimmed.startsWith("#")) ||
      (lang === "curl" && trimmed.startsWith("#")) ||
      (lang === "javascript" && trimmed.startsWith("//"))
    ) {
      appendToken(lineEl, "tok-comment", line);
      return;
    }

    const tokenPattern =
      /("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`|\b(?:import|from|as|def|async|await|return|const|let|var|if|else|for|in|with|class|export|default|curl)\b|\b(?:GET|POST|PUT|DELETE|PATCH|OPTIONS)\b|\b(?:true|false|null|None|True|False|-?\d+(?:\.\d+)?)\b|(?:^|\s)(?:-[A-Za-z]|--[A-Za-z0-9-]+)|#.*$|\/\/.*$)/g;

    let lastIndex = 0;
    let match;
    while ((match = tokenPattern.exec(line)) !== null) {
      const idx = match.index;
      if (idx > lastIndex) {
        appendToken(lineEl, "", line.slice(lastIndex, idx));
      }
      const token = match[0];
      if (token.startsWith("#") || token.startsWith("//")) {
        appendToken(lineEl, "tok-comment", token);
      } else if (
        token.startsWith('"') ||
        token.startsWith("'") ||
        token.startsWith("`")
      ) {
        const after = line.slice(tokenPattern.lastIndex);
        const isJsonKey = /^\s*:/.test(after);
        appendToken(lineEl, isJsonKey ? "tok-key" : "tok-string", token);
      } else if (/^\s*-/.test(token)) {
        const lead = token.match(/^\s*/)[0];
        if (lead) {
          appendToken(lineEl, "", lead);
        }
        appendToken(lineEl, "tok-key", token.slice(lead.length));
      } else if (/^(GET|POST|PUT|DELETE|PATCH|OPTIONS)$/.test(token)) {
        appendToken(lineEl, "tok-method", token);
      } else if (
        /^(true|false|null|None|True|False|-?\d+(?:\.\d+)?)$/.test(token)
      ) {
        appendToken(lineEl, "tok-number", token);
      } else {
        appendToken(lineEl, "tok-keyword", token);
      }
      lastIndex = tokenPattern.lastIndex;
    }

    if (lastIndex < line.length) {
      appendToken(lineEl, "", line.slice(lastIndex));
    }
  }

  function highlightCode(code, langKey, options) {
    const opts = options || {};
    const showLineNumbers = opts.lineNumbers !== false;
    const frag = document.createDocumentFragment();
    const lang = String(langKey || "").toLowerCase();
    const normalized =
      lang.indexOf("python") !== -1
        ? "python"
        : lang.indexOf("javascript") !== -1 || lang.indexOf("js") !== -1
          ? "javascript"
          : lang.indexOf("json") !== -1
            ? "json"
            : "curl";

    const lines = String(code || "").split("\n");
    lines.forEach(function (line, idx) {
      if (showLineNumbers) {
        const row = document.createElement("div");
        row.className = "code-line";

        const ln = document.createElement("span");
        ln.className = "code-ln";
        ln.textContent = String(idx + 1);
        row.appendChild(ln);

        const textEl = document.createElement("span");
        textEl.className = "code-text";
        highlightLine(textEl, line, normalized);
        row.appendChild(textEl);

        frag.appendChild(row);
      } else {
        highlightLine(frag, line, normalized);
        if (idx < lines.length - 1) {
          frag.appendChild(document.createTextNode("\n"));
        }
      }
    });
    return frag;
  }

  function clearAlert(element) {
    setStatus(element, "", "info");
  }

  let _toasterEl = null;

  function ensureToaster() {
    if (_toasterEl && document.body.contains(_toasterEl)) {
      return _toasterEl;
    }
    const ol = document.createElement("ol");
    ol.className = "sonner-toaster";
    ol.setAttribute("aria-live", "polite");
    ol.setAttribute("aria-label", "Notifications");
    document.body.appendChild(ol);
    _toasterEl = ol;
    return ol;
  }

  function createToastIcon(kind) {
    const ns = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(ns, "svg");
    svg.setAttribute("width", "16");
    svg.setAttribute("height", "16");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("fill", "none");
    svg.setAttribute("stroke", "currentColor");
    svg.setAttribute("stroke-width", "2");
    svg.setAttribute("stroke-linecap", "round");
    svg.setAttribute("stroke-linejoin", "round");
    svg.setAttribute("aria-hidden", "true");

    const addPath = (d) => {
      const p = document.createElementNS(ns, "path");
      p.setAttribute("d", d);
      svg.appendChild(p);
    };
    const addCircle = () => {
      const c = document.createElementNS(ns, "circle");
      c.setAttribute("cx", "12");
      c.setAttribute("cy", "12");
      c.setAttribute("r", "10");
      svg.appendChild(c);
    };

    if (kind === "success") {
      addCircle();
      addPath("m9 12 2 2 4-4");
    } else if (kind === "error") {
      addCircle();
      addPath("m15 9-6 6");
      addPath("m9 9 6 6");
    } else if (kind === "warning") {
      addPath("m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3Z");
      addPath("M12 9v4");
      addPath("M12 17h.01");
    } else {
      addCircle();
      addPath("M12 16v-4");
      addPath("M12 8h.01");
    }
    return svg;
  }

  function toast(messageOrOpts, kindArg) {
    const opts =
      typeof messageOrOpts === "string"
        ? { title: messageOrOpts, kind: kindArg || "info", duration: 8000 }
        : Object.assign({ kind: kindArg || "info", duration: 8000 }, messageOrOpts || {});
    const titleText = String(opts.title || opts.message || "").trim();
    if (!titleText) {
      return;
    }
    const kind = ["success", "error", "warning", "info"].includes(opts.kind) ? opts.kind : "info";
    const duration = typeof opts.duration === "number" && opts.duration > 0 ? opts.duration : 8000;

    const toaster = ensureToaster();
    while (toaster.children.length >= 5) {
      toaster.removeChild(toaster.firstElementChild);
    }

    const li = document.createElement("li");
    li.className = "sonner-toast sonner-toast-" + kind;
    li.setAttribute("role", kind === "error" ? "alert" : "status");

    const iconWrap = document.createElement("span");
    iconWrap.className = "sonner-icon";
    iconWrap.appendChild(createToastIcon(kind));

    const content = document.createElement("div");
    content.className = "sonner-content";
    const titleEl = document.createElement("div");
    titleEl.className = "sonner-title";
    titleEl.textContent = titleText;
    content.appendChild(titleEl);

    if (opts.description) {
      const descEl = document.createElement("div");
      descEl.className = "sonner-desc";
      descEl.textContent = String(opts.description);
      content.appendChild(descEl);
    }

    const closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.className = "sonner-close";
    closeBtn.setAttribute("aria-label", "Dismiss notification");
    closeBtn.textContent = "×";

    const progress = document.createElement("div");
    progress.className = "sonner-progress";
    progress.style.animationDuration = duration + "ms";

    li.append(iconWrap, content, closeBtn, progress);
    toaster.appendChild(li);

    let remaining = duration;
    let startedAt = Date.now();
    let timerId = null;
    let dismissed = false;

    const dismiss = () => {
      if (dismissed) return;
      dismissed = true;
      if (timerId) clearTimeout(timerId);
      li.classList.add("sonner-toast-leaving");
      setTimeout(() => {
        if (li.parentNode) li.parentNode.removeChild(li);
      }, 190);
    };

    const scheduleDismiss = () => {
      startedAt = Date.now();
      timerId = setTimeout(dismiss, remaining);
    };

    li.addEventListener("mouseenter", () => {
      if (timerId) {
        clearTimeout(timerId);
        timerId = null;
      }
      remaining = Math.max(0, remaining - (Date.now() - startedAt));
    });

    li.addEventListener("mouseleave", () => {
      if (!dismissed && remaining > 0) {
        scheduleDismiss();
      }
    });

    closeBtn.addEventListener("click", dismiss);
    scheduleDismiss();
  }

  const THEME_KEY = "gw_theme";

  function getTheme() {
    try {
      const saved = window.localStorage.getItem(THEME_KEY);
      if (saved === "light" || saved === "dark") {
        return saved;
      }
    } catch (_err) {}
    return "light";
  }

  function applyTheme(theme) {
    const next = theme === "dark" ? "dark" : "light";
    document.documentElement.setAttribute("data-theme", next);
    try {
      window.localStorage.setItem(THEME_KEY, next);
    } catch (_err) {}
    return next;
  }

  function renderThemeIcon(button, theme) {
    if (!button) {
      return;
    }
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("width", "16");
    svg.setAttribute("height", "16");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("fill", "none");
    svg.setAttribute("stroke", "currentColor");
    svg.setAttribute("stroke-width", "1.8");
    svg.setAttribute("stroke-linecap", "round");
    svg.setAttribute("stroke-linejoin", "round");

    if (theme === "dark") {
      const circle = document.createElementNS("http://www.w3.org/2000/svg", "circle");
      circle.setAttribute("cx", "12");
      circle.setAttribute("cy", "12");
      circle.setAttribute("r", "4");
      svg.appendChild(circle);
      ["M12 2v2", "M12 20v2", "m4.93 4.93 1.41 1.41", "m17.66 17.66 1.41 1.41", "M2 12h2", "M20 12h2", "m6.34 17.66-1.41 1.41", "m19.07 4.93-1.41 1.41"].forEach(function (d) {
        const p = document.createElementNS("http://www.w3.org/2000/svg", "path");
        p.setAttribute("d", d);
        svg.appendChild(p);
      });
      button.setAttribute("data-tooltip", "Switch to light theme");
      button.setAttribute("aria-label", "Switch to light theme");
    } else {
      const moon = document.createElementNS("http://www.w3.org/2000/svg", "path");
      moon.setAttribute("d", "M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z");
      svg.appendChild(moon);
      button.setAttribute("data-tooltip", "Switch to dark theme");
      button.setAttribute("aria-label", "Switch to dark theme");
    }
    button.replaceChildren(svg);
  }

  function initTheme(button) {
    let current = applyTheme(getTheme());
    renderThemeIcon(button, current);
    if (button) {
      button.addEventListener("click", function () {
        current = applyTheme(current === "dark" ? "light" : "dark");
        renderThemeIcon(button, current);
      });
    }
    return current;
  }

  function formatTime(iso, options) {
    if (!iso) {
      return "-";
    }
    const opts = options || {};
    const date = new Date(iso);
    if (Number.isNaN(date.getTime())) {
      return String(iso);
    }
    const diffSec = Math.round((Date.now() - date.getTime()) / 1000);
    if (opts.relative && diffSec >= -5 && diffSec < 86400) {
      if (diffSec < 15) return "Just now";
      if (diffSec < 60) return diffSec + "s ago";
      if (diffSec < 3600) return Math.floor(diffSec / 60) + "m ago";
      return Math.floor(diffSec / 3600) + "h ago";
    }
    if (opts.timeOnly) {
      return date.toLocaleTimeString([], {
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
      });
    }
    return date.toLocaleString([], {
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  }

  function formatDuration(totalSeconds) {
    const secs = Math.max(0, Math.round(Number(totalSeconds || 0)));
    if (secs < 60) return secs + "s";
    const mins = Math.floor(secs / 60);
    const remSecs = secs % 60;
    if (mins < 60) return mins + "m " + remSecs + "s";
    const hours = Math.floor(mins / 60);
    const remMins = mins % 60;
    if (hours < 24) return hours + "h " + remMins + "m";
    const days = Math.floor(hours / 24);
    const remHours = hours % 24;
    return days + "d " + remHours + "h";
  }

  function formatProviderName(id) {
    const key = String(id || "").trim().toLowerCase();
    if (key === "groq") return "Groq";
    if (key === "gemini") return "Google Gemini";
    if (key === "nvidia") return "NVIDIA Nemotron";
    return id ? String(id) : "Unknown";
  }

  function initTooltips() {
    if (window.__gwTooltipsReady) {
      return;
    }
    window.__gwTooltipsReady = true;

    let tipEl = null;
    let activeTarget = null;

    function ensureTip() {
      if (!tipEl) {
        tipEl = document.createElement("div");
        tipEl.className = "gw-tooltip";
        tipEl.setAttribute("role", "tooltip");
        document.body.appendChild(tipEl);
      }
      return tipEl;
    }

    function hideTip() {
      activeTarget = null;
      if (tipEl) {
        tipEl.classList.remove("visible");
      }
    }

    function renderTipContent(tip, rawText) {
      const frag = document.createDocumentFragment();
      const pattern = /\{\{([pmnge]):([^}]+)\}\}/g;
      let lastIdx = 0;
      let match;
      while ((match = pattern.exec(rawText)) !== null) {
        if (match.index > lastIdx) {
          frag.appendChild(document.createTextNode(rawText.slice(lastIdx, match.index)));
        }
        const span = document.createElement("span");
        span.className = "tip-tok tip-" + match[1];
        span.textContent = match[2];
        frag.appendChild(span);
        lastIdx = pattern.lastIndex;
      }
      if (lastIdx < rawText.length) {
        frag.appendChild(document.createTextNode(rawText.slice(lastIdx)));
      }
      tip.replaceChildren(frag);
    }

    function showTip(target) {
      const text = target.getAttribute("data-tooltip");
      if (!text) {
        return;
      }
      if (target.hasAttribute("data-tooltip-truncated")) {
        const truncEl = target.querySelector(".docs-nav-text") || target;
        if (truncEl.scrollWidth <= truncEl.clientWidth + 1) {
          return;
        }
      }
      activeTarget = target;
      const tip = ensureTip();
      renderTipContent(tip, text);
      tip.classList.remove("visible");

      const rect = target.getBoundingClientRect();
      const pos = target.getAttribute("data-tooltip-pos") || "top";
      tip.style.left = "0px";
      tip.style.top = "0px";
      const tipRect = tip.getBoundingClientRect();

      let left = rect.left + (rect.width - tipRect.width) / 2;
      let top = rect.top - tipRect.height - 8;

      if (pos === "right") {
        left = rect.right + 10;
        top = rect.top + (rect.height - tipRect.height) / 2;
      } else if (pos === "bottom" || top < 8) {
        top = rect.bottom + 8;
      }

      left = Math.max(8, Math.min(left, window.innerWidth - tipRect.width - 8));
      top = Math.max(8, Math.min(top, window.innerHeight - tipRect.height - 8));

      tip.style.left = Math.round(left) + "px";
      tip.style.top = Math.round(top) + "px";
      tip.classList.add("visible");
    }

    document.addEventListener("mouseover", function (ev) {
      const target = ev.target && ev.target.closest ? ev.target.closest("[data-tooltip]") : null;
      if (!target) {
        if (activeTarget) hideTip();
        return;
      }
      if (target !== activeTarget) {
        showTip(target);
      }
    });

    document.addEventListener("mouseout", function (ev) {
      if (!activeTarget) return;
      const related = ev.relatedTarget && ev.relatedTarget.closest ? ev.relatedTarget.closest("[data-tooltip]") : null;
      if (related !== activeTarget) {
        hideTip();
      }
    });

    document.addEventListener("focusin", function (ev) {
      const target = ev.target && ev.target.closest ? ev.target.closest("[data-tooltip]") : null;
      if (target) showTip(target);
    });

    document.addEventListener("focusout", function () {
      hideTip();
    });

    window.addEventListener("scroll", hideTip, { passive: true, capture: true });
  }

  function createSkeleton(className) {
    const span = document.createElement("span");
    span.className = "sk " + (className || "sk-md");
    span.setAttribute("aria-hidden", "true");
    return span;
  }

  function renderTableSkeleton(tbody, widths, rowCount) {
    if (!tbody) return;
    const rows = [];
    const count = rowCount || 3;
    for (let r = 0; r < count; r += 1) {
      const tr = document.createElement("tr");
      widths.forEach(function (w) {
        const td = document.createElement("td");
        const sk = document.createElement("span");
        sk.className = "sk";
        sk.style.width = w;
        sk.style.height = "14px";
        sk.setAttribute("aria-hidden", "true");
        td.appendChild(sk);
        tr.appendChild(td);
      });
      rows.push(tr);
    }
    tbody.replaceChildren.apply(tbody, rows);
  }

  function createEyeIcon(isVisible) {
    const ns = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(ns, "svg");
    svg.setAttribute("width", "16");
    svg.setAttribute("height", "16");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("fill", "none");
    svg.setAttribute("stroke", "currentColor");
    svg.setAttribute("stroke-width", "1.5");
    svg.setAttribute("stroke-linecap", "round");
    svg.setAttribute("stroke-linejoin", "round");
    svg.setAttribute("aria-hidden", "true");

    if (isVisible) {
      const p1 = document.createElementNS(ns, "path");
      p1.setAttribute("d", "M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94");
      const p2 = document.createElementNS(ns, "path");
      p2.setAttribute("d", "M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19");
      const p3 = document.createElementNS(ns, "path");
      p3.setAttribute("d", "M14.12 14.12a3 3 0 1 1-4.24-4.24");
      const line = document.createElementNS(ns, "line");
      line.setAttribute("x1", "1");
      line.setAttribute("y1", "1");
      line.setAttribute("x2", "23");
      line.setAttribute("y2", "23");
      svg.append(p1, p2, p3, line);
    } else {
      const path = document.createElementNS(ns, "path");
      path.setAttribute("d", "M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z");
      const circle = document.createElementNS(ns, "circle");
      circle.setAttribute("cx", "12");
      circle.setAttribute("cy", "12");
      circle.setAttribute("r", "3");
      svg.append(path, circle);
    }
    return svg;
  }

  function initPasswordToggles(root) {
    const scope = root || document;
    const buttons = scope.querySelectorAll("[data-password-toggle]");
    buttons.forEach(function (btn) {
      if (btn.dataset.pwBound === "1") {
        return;
      }
      btn.dataset.pwBound = "1";
      const targetId = btn.getAttribute("data-password-toggle");
      const input = targetId
        ? document.getElementById(targetId)
        : btn.parentElement && btn.parentElement.querySelector("input");
      if (!input) {
        return;
      }

      function syncState() {
        const visible = input.type === "text";
        btn.setAttribute("aria-pressed", visible ? "true" : "false");
        btn.setAttribute("aria-label", visible ? "Hide password" : "Show password");
        btn.setAttribute("title", visible ? "Hide password" : "Show password");
        btn.replaceChildren(createEyeIcon(visible));
      }

      syncState();
      btn.addEventListener("click", function () {
        input.type = input.type === "password" ? "text" : "password";
        syncState();
        input.focus();
      });

      const form = input.form;
      if (form && form.dataset.pwResetBound !== "1") {
        form.dataset.pwResetBound = "1";
        form.addEventListener("reset", function () {
          window.setTimeout(function () {
            form.querySelectorAll("[data-password-toggle]").forEach(function (b) {
              const id = b.getAttribute("data-password-toggle");
              const inp = id ? document.getElementById(id) : null;
              if (inp && inp.type !== "password") {
                inp.type = "password";
                b.setAttribute("aria-pressed", "false");
                b.setAttribute("aria-label", "Show password");
                b.setAttribute("title", "Show password");
                b.replaceChildren(createEyeIcon(false));
              }
            });
          }, 0);
        });
      }
    });
  }

  applyTheme(getTheme());
  initTooltips();
  initPasswordToggles(document);

  window.GatewayUI = {
    SESSION_KEY: SESSION_KEY,
    getTheme: getTheme,
    applyTheme: applyTheme,
    initTheme: initTheme,
    initTooltips: initTooltips,
    initPasswordToggles: initPasswordToggles,
    getSession: getSession,
    setSession: setSession,
    clearSession: clearSession,
    clearToken: clearSession,
    requireAuth: requireAuth,
    escapeHtml: escapeHtml,
    setStatus: setStatus,
    showAlert: setStatus,
    hideAlert: clearAlert,
    clearAlert: clearAlert,
    toast: toast,
    renderQrCode: renderQrCode,
    apiFetch: apiFetch,
    highlightCode: highlightCode,
    formatTime: formatTime,
    formatDuration: formatDuration,
    formatProviderName: formatProviderName,
    createSkeleton: createSkeleton,
    renderTableSkeleton: renderTableSkeleton,
  };
})();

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

  window.GatewayUI = {
    SESSION_KEY: SESSION_KEY,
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
    renderQrCode: renderQrCode,
    apiFetch: apiFetch,
    highlightCode: highlightCode,
  };
})();

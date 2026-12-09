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

  window.GatewayUI = {
    SESSION_KEY: SESSION_KEY,
    getSession: getSession,
    setSession: setSession,
    clearSession: clearSession,
    requireAuth: requireAuth,
    escapeHtml: escapeHtml,
    setStatus: setStatus,
    renderQrCode: renderQrCode,
    apiFetch: apiFetch,
  };
})();

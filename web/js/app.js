/* ==========================================================================
   NutriScan AI — shared frontend runtime
   Config bootstrap, Supabase auth, API client, offline cache, UI helpers.
   ========================================================================== */
(function () {
  "use strict";

  const DEMO_TOKEN_KEY = "nutriscan_demo_token";
  const CONFIG_CACHE_KEY = "nutriscan_config_v1";
  const USER_CACHE_KEY = "nutriscan_user_v1";
  const CACHE_PREFIX = "nutriscan_cache_v1:";

  const state = {
    config: null,
    supabase: null,
    demoToken: null,
    user: null,
    online: navigator.onLine,
  };

  /* ---------- API client -------------------------------------------------- */
  class ApiRequestError extends Error {
    constructor(message, status, code) {
      super(message);
      this.status = status;
      this.code = code;
    }
  }

  async function accessToken() {
    if (state.demoToken) return state.demoToken;
    if (state.supabase) {
      const { data } = await state.supabase.auth.getSession();
      return data.session ? data.session.access_token : null;
    }
    return null;
  }

  async function api(path, options = {}) {
    if (!navigator.onLine) {
      const error = new Error("You are offline. Showing cached information where available.");
      error.offline = true;
      throw error;
    }
    const token = await accessToken();
    const headers = Object.assign(
      { "Content-Type": "application/json" },
      options.headers || {}
    );
    if (token) headers.Authorization = "Bearer " + token;

    const response = await fetch(path, Object.assign({}, options, { headers }));
    let body = null;
    try {
      body = await response.json();
    } catch (_) {
      body = null;
    }
    if (!response.ok) {
      const message =
        (body && body.error && body.error.message) || "Request failed (" + response.status + ").";
      const code = (body && body.error && body.error.code) || "request_failed";
      throw new ApiRequestError(message, response.status, code);
    }
    return body;
  }

  /** Only an explicit server rejection counts as an auth failure. */
  function isAuthError(error) {
    if (!error || error.offline) return false;
    if (error.status === 401) return true;
    const code = String(error.code || "").toLowerCase();
    return /unauthor|invalid[-_ ]?token|token[-_ ]?invalid|invalid[-_ ]?credentials|authentication[-_ ]?failed/.test(code);
  }

  /* ---------- Offline cache ---------------------------------------------- */
  function cacheSet(key, value) {
    try {
      localStorage.setItem(
        CACHE_PREFIX + key,
        JSON.stringify({ savedAt: new Date().toISOString(), value })
      );
    } catch (_) {
      /* storage full or unavailable — offline cache is best effort */
    }
  }

  function cacheGet(key) {
    try {
      const raw = localStorage.getItem(CACHE_PREFIX + key);
      if (!raw) return null;
      const parsed = JSON.parse(raw);
      return { savedAt: parsed.savedAt, value: parsed.value };
    } catch (_) {
      return null;
    }
  }

  function cacheRemove(key) {
    try {
      localStorage.removeItem(CACHE_PREFIX + key);
    } catch (_) {}
  }

  function readCachedConfig() {
    try {
      const raw = localStorage.getItem(CONFIG_CACHE_KEY);
      if (!raw) return null;
      const parsed = JSON.parse(raw);
      return parsed && typeof parsed === "object" && !Array.isArray(parsed) ? parsed : null;
    } catch (_) {
      return null;
    }
  }

  function writeCachedConfig(config) {
    try {
      localStorage.setItem(CONFIG_CACHE_KEY, JSON.stringify(config));
    } catch (_) {
      /* storage unavailable — config cache is best effort */
    }
  }

  function readCachedUser() {
    try {
      const raw = localStorage.getItem(USER_CACHE_KEY);
      if (!raw) return null;
      const parsed = JSON.parse(raw);
      return parsed && typeof parsed === "object" && !Array.isArray(parsed) ? parsed : null;
    } catch (_) {
      return null;
    }
  }

  function cacheUser(user) {
    try {
      if (user) localStorage.setItem(USER_CACHE_KEY, JSON.stringify(user));
      else localStorage.removeItem(USER_CACHE_KEY);
    } catch (_) {
      /* storage unavailable — user cache is best effort */
    }
  }

  /** Shared cleanup for sign-out and destructive account actions. */
  function clearLocalData() {
    try {
      localStorage.removeItem(DEMO_TOKEN_KEY);
      localStorage.removeItem(USER_CACHE_KEY);
      localStorage.removeItem(CONFIG_CACHE_KEY);
      const keys = [];
      for (let i = 0; i < localStorage.length; i += 1) {
        const key = localStorage.key(i);
        if (key && key.indexOf(CACHE_PREFIX) === 0) keys.push(key);
      }
      keys.forEach(function (key) {
        localStorage.removeItem(key);
      });
    } catch (_) {
      /* storage unavailable — nothing to clear */
    }
    state.demoToken = null;
    state.user = null;
  }

  /** Forget one scan in every local cache that could still reference it. */
  function forgetCachedScan(id) {
    if (id === null || id === undefined) return;
    cacheRemove("scan:" + id);
    const cached = cacheGet("history");
    if (cached && Array.isArray(cached.value)) {
      cacheSet(
        "history",
        cached.value.filter(function (item) {
          return String(item && item.id) !== String(id);
        })
      );
    }
  }

  /** Drop all cached scans and the cached history index. */
  function clearScanCaches() {
    cacheRemove("history");
    try {
      const scanPrefix = CACHE_PREFIX + "scan:";
      const keys = [];
      for (let i = 0; i < localStorage.length; i += 1) {
        const key = localStorage.key(i);
        if (key && key.indexOf(scanPrefix) === 0) keys.push(key);
      }
      keys.forEach(function (key) {
        localStorage.removeItem(key);
      });
    } catch (_) {
      /* storage unavailable — nothing to clear */
    }
  }

  /* ---------- Boot -------------------------------------------------------- */
  function defaultConfig() {
    return {
      demo_mode_available: false,
      supabase_url: "",
      supabase_anon_key: "",
      ai_enabled: false,
      app_version: "",
    };
  }

  async function loadConfig() {
    if (state.config) return state.config;
    // Offline bootstrap: never throw when the network is unavailable.
    if (!navigator.onLine) {
      state.config = readCachedConfig() || defaultConfig();
      return state.config;
    }
    try {
      const response = await fetch("/api/config");
      if (!response.ok) throw new Error("Could not load application configuration.");
      const config = await response.json();
      if (!config || typeof config !== "object") throw new Error("Invalid configuration response.");
      state.config = config;
      writeCachedConfig(config);
      return config;
    } catch (_) {
      state.config = readCachedConfig() || defaultConfig();
      return state.config;
    }
  }

  async function initSupabase() {
    const config = await loadConfig();
    if (state.supabase) return state.supabase;
    if (!config.supabase_url || !config.supabase_anon_key) return null;
    if (typeof window.supabase === "undefined") {
      console.warn("Supabase JS library is not loaded.");
      return null;
    }
    state.supabase = window.supabase.createClient(
      config.supabase_url,
      config.supabase_anon_key,
      { auth: { persistSession: true, autoRefreshToken: true, detectSessionInUrl: true } }
    );
    return state.supabase;
  }

  async function restoreSession() {
    state.demoToken = localStorage.getItem(DEMO_TOKEN_KEY) || null;
    let client = null;
    try {
      client = await initSupabase();
    } catch (_) {
      client = null;
    }

    if (state.demoToken) {
      try {
        const data = await api("/api/auth/session");
        state.user = data && data.user ? data.user : null;
        if (state.user) cacheUser(state.user);
        return state.user;
      } catch (error) {
        if (isAuthError(error)) {
          clearLocalData();
          return null;
        }
        // Offline, network error or 5xx: keep the demo token and fall back to the
        // last known identity so a transient failure is not treated as sign-out.
        state.user = readCachedUser();
        if (state.user) return state.user;
        state.user = { name: "Demo", is_demo: true, offline: true };
        return state.user;
      }
    }

    if (!client) {
      const cached = readCachedUser();
      if (cached && !navigator.onLine) {
        state.user = cached;
        return cached;
      }
      return null;
    }

    let session = null;
    try {
      const result = await client.auth.getSession();
      session = result && result.data ? result.data.session : null;
    } catch (_) {
      session = null;
    }
    if (!session) {
      const cached = readCachedUser();
      if (cached && !navigator.onLine) {
        state.user = cached;
        return cached;
      }
      return null;
    }

    try {
      const info = await api("/api/auth/session");
      state.user = Object.assign({}, info.user, {
        avatar_url: info.user.avatar_url || (session.user.user_metadata || {}).avatar_url,
      });
      cacheUser(state.user);
      return state.user;
    } catch (error) {
      if (isAuthError(error)) {
        clearLocalData();
        return null;
      }
      state.user = readCachedUser();
      if (state.user) return state.user;
      state.user = Object.assign({}, session.user, { offline: true });
      return state.user;
    }
  }

  /** Defence in depth: only a single-slash, root-relative path is accepted. */
  function redirectUrl(next) {
    const path =
      typeof next === "string" &&
      next.charAt(0) === "/" &&
      next.charAt(1) !== "/" &&
      next.charAt(1) !== "\\" &&
      next.indexOf("\\") === -1
        ? next
        : "/dashboard.html";
    return window.location.origin + path;
  }

  async function signInWithGoogle(next) {
    const client = await initSupabase();
    if (!client) {
      throw new Error(
        "Google sign-in is not configured. Add SUPABASE_URL and SUPABASE_ANON_KEY on the server, or use demo mode."
      );
    }
    const { error } = await client.auth.signInWithOAuth({
      provider: "google",
      options: { redirectTo: redirectUrl(next) },
    });
    if (error) throw error;
  }

  async function signInWithEmail(email, next) {
    const client = await initSupabase();
    if (!client) throw new Error("Supabase is not configured on this server.");
    const { error } = await client.auth.signInWithOtp({
      email,
      options: { emailRedirectTo: redirectUrl(next) },
    });
    if (error) throw error;
  }

  async function demoLogin() {
    const response = await fetch("/api/auth/demo", { method: "POST" });
    const body = await response.json();
    if (!response.ok) {
      throw new Error((body.error && body.error.message) || "Demo mode is unavailable.");
    }
    localStorage.setItem(DEMO_TOKEN_KEY, body.token);
    state.demoToken = body.token;
    return body;
  }

  async function signOut() {
    clearLocalData();
    if (state.supabase) {
      try {
        await state.supabase.auth.signOut();
      } catch (_) {}
    }
    window.location.href = "/index.html";
  }

  /* ---------- Navigation -------------------------------------------------- */
  const NAV_ITEMS = [
    { href: "/dashboard.html", label: "Dashboard", icon: "home", key: "dashboard" },
    { href: "/analysis.html", label: "Scan", icon: "scan", key: "analysis" },
    { href: "/history.html", label: "History", icon: "history", key: "history" },
    { href: "/compare.html", label: "Compare", icon: "compare", key: "compare" },
    { href: "/profile.html", label: "Profile", icon: "profile", key: "profile" },
  ];

  function navIcon(name) {
    return `<svg class="nav-icon" aria-hidden="true"><use href="/assets/icons/sprite.svg#${name}"></use></svg>`;
  }

  function renderNav(active) {
    const header = document.getElementById("app-header");
    if (header) {
      const links = NAV_ITEMS.map(
        (item) =>
          `<a class="nav-link ${item.key === active ? "active" : ""}" href="${item.href}">${navIcon(item.icon)}${item.label}</a>`
      ).join("");
      const name = (state.user && state.user.name) || "Account";
      const initials = name
        .split(" ")
        .map((part) => part[0])
        .join("")
        .slice(0, 2)
        .toUpperCase();
      const avatar = state.user && state.user.avatar_url
        ? `<img class="avatar" src="${escapeHtml(state.user.avatar_url)}" alt="">`
        : `<div class="avatar" aria-hidden="true">${escapeHtml(initials)}</div>`;
      header.innerHTML = `
        <div class="container topbar-inner">
          <a class="brand" href="/dashboard.html">
            <span class="brand-mark"><img src="/assets/img/logo-mark.svg" alt="" width="40" height="40" /></span><span>NutriScan<span style="color:var(--green-600)">AI</span></span>
          </a>
          <nav class="nav-links" aria-label="Main navigation">${links}</nav>
          <div class="nav-actions">
            ${avatar}
            <button class="btn btn-sm btn-secondary install-btn" id="install-app-btn" type="button" hidden>Install app</button>
            <button class="btn btn-sm btn-secondary" id="signout-btn" type="button">Sign out</button>
          </div>
        </div>`;
      const signout = document.getElementById("signout-btn");
      if (signout) signout.addEventListener("click", signOut);
      const install = document.getElementById("install-app-btn");
      if (install) {
        install.hidden = !deferredInstallPrompt;
        install.addEventListener("click", promptInstall);
      }
    }

    const bottom = document.getElementById("app-bottom-nav");
    if (bottom) {
      bottom.innerHTML = NAV_ITEMS.map(
        (item) => `
        <a class="nav-link ${item.key === active ? "active" : ""}" href="${item.href}">
          <span class="icon" aria-hidden="true">${navIcon(item.icon)}</span>${item.label}
        </a>`
      ).join("");
      document.body.classList.add("has-bottom-nav");
    }
    renderStatusBanners();
  }

  function renderStatusBanners() {
    const holder = document.getElementById("status-banners");
    if (!holder) return;
    const banners = [];
    if (state.user && state.user.is_demo) {
      banners.push(
        `<div class="demo-banner">Demo account — all data shown here is <strong>sample data</strong>, not a real profile.</div>`
      );
    }
    if (!navigator.onLine) {
      banners.push(
        `<div class="offline-banner">You are offline. Showing previously cached information, which may be out of date.</div>`
      );
    }
    holder.innerHTML = banners.join("");
  }

  /* ---------- UI helpers -------------------------------------------------- */
  function escapeHtml(value) {
    if (value === null || value === undefined) return "";
    return String(value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function toast(message, type = "success", timeout = 4000) {
    let host = document.querySelector(".toast-host");
    if (!host) {
      host = document.createElement("div");
      host.className = "toast-host";
      host.setAttribute("role", "status");
      host.setAttribute("aria-live", "polite");
      document.body.appendChild(host);
    }
    const node = document.createElement("div");
    node.className = "toast" + (type === "error" ? " error" : "");
    node.textContent = message;
    host.appendChild(node);
    setTimeout(() => node.remove(), timeout);
  }

  function confirmDialog({ title, message, confirmLabel = "Confirm", danger = false }) {
    return new Promise((resolve) => {
      const backdrop = document.createElement("div");
      backdrop.className = "modal-backdrop";
      backdrop.innerHTML = `
        <div class="modal" role="dialog" aria-modal="true" aria-labelledby="modal-title">
          <h3 id="modal-title">${escapeHtml(title)}</h3>
          <p class="muted">${escapeHtml(message)}</p>
          <div class="actions">
            <button class="btn btn-secondary" data-action="cancel" type="button">Cancel</button>
            <button class="btn ${danger ? "btn-danger" : "btn-primary"}" data-action="ok" type="button">${escapeHtml(confirmLabel)}</button>
          </div>
        </div>`;
      document.body.appendChild(backdrop);
      const close = (value) => {
        backdrop.remove();
        resolve(value);
      };
      backdrop.querySelector('[data-action="cancel"]').addEventListener("click", () => close(false));
      backdrop.querySelector('[data-action="ok"]').addEventListener("click", () => close(true));
      backdrop.addEventListener("click", (event) => {
        if (event.target === backdrop) close(false);
      });
      document.addEventListener(
        "keydown",
        function onKey(event) {
          if (event.key === "Escape") {
            document.removeEventListener("keydown", onKey);
            close(false);
          }
        },
        { once: true }
      );
    });
  }

  const UNSCORED_COLOR = "#7f8c8d";

  /** An unscored product must never be displayed as a numeric zero. */
  function isUnscored(score, options) {
    const opts = options || {};
    if (opts.scored === false) return true;
    const category = String(opts.category || "").trim().toLowerCase();
    if (
      category === "insufficient data" ||
      category === "unscored" ||
      category === "not scoreable" ||
      category === "not available"
    ) {
      return true;
    }
    if (score === null || score === undefined) return true;
    if (typeof score === "string" && score.trim() === "") return true;
    if (typeof score === "boolean") return true;
    return !Number.isFinite(Number(score));
  }

  function scoreColor(score, options) {
    if (isUnscored(score, options)) return UNSCORED_COLOR;
    const value = Number(score);
    if (value >= 95) return "#1b7f4b";
    if (value >= 75) return "#5aa832";
    if (value >= 50) return "#e0a400";
    return value === 0 ? UNSCORED_COLOR : "#c0392b";
  }

  function scoreBadgeClass(category) {
    switch ((category || "").toLowerCase()) {
      case "excellent": return "badge-green";
      case "good": return "badge-lime";
      case "moderate": return "badge-amber";
      case "poor": return "badge-red";
      case "insufficient data": return "badge-grey";
      default: return "badge-grey";
    }
  }

  function scoreRing(score, category, options = {}) {
    const opts = Object.assign({}, options || {});
    if (category !== null && category !== undefined) opts.category = category;
    const unscored = isUnscored(score, opts);
    const value = unscored ? 0 : Number(score);
    const color = unscored ? UNSCORED_COLOR : scoreColor(value, opts);
    const size = opts.small ? "small" : "";
    const label = unscored ? "Score not available" : "Score " + value + " out of 100";
    return `<div class="score-ring ${size}${unscored ? " unscored" : ""}" style="--value:${value};--ring-color:${color}" role="img" aria-label="${label}">
      <div class="center"><div class="score-value">${unscored ? "—" : value}</div>${unscored ? "" : '<div class="score-unit">/ 100</div>'}</div>
    </div>`;
  }

  function formatDate(value) {
    if (!value) return "—";
    const date = new Date(value);
    if (isNaN(date.getTime())) return "—";
    return date.toLocaleString(undefined, {
      day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit",
    });
  }

  function setBusy(button, busy, busyLabel = "Please wait…") {
    if (!button) return;
    if (busy) {
      button.dataset.originalHtml = button.innerHTML;
      button.disabled = true;
      button.innerHTML = `<span class="spinner"></span> ${escapeHtml(busyLabel)}`;
    } else {
      button.disabled = false;
      if (button.dataset.originalHtml) button.innerHTML = button.dataset.originalHtml;
    }
  }

  function skeleton(lines = 3) {
    let html = "";
    for (let i = 0; i < lines; i += 1) {
      html += `<div class="skeleton skeleton-line ${i === lines - 1 ? "w-60" : ""}"></div>`;
    }
    return html;
  }

  function requireAuthRedirect() {
    window.location.href = "/login.html?next=" + encodeURIComponent(window.location.pathname + window.location.search);
  }

  /** Shared boot for protected pages. Returns { user } or redirects. */
  async function bootProtectedPage(activeNav) {
    await loadConfig();
    const user = await restoreSession();
    if (!user) {
      requireAuthRedirect();
      return null;
    }
    renderNav(activeNav);
    window.addEventListener("online", () => {
      state.online = true;
      renderStatusBanners();
      toast("Back online. Cached results will refresh when you reload.");
    });
    window.addEventListener("offline", () => {
      state.online = false;
      renderStatusBanners();
    });
    return user;
  }

  /* ---------- Progressive web app ---------------------------------------- */
  let deferredInstallPrompt = null;

  window.addEventListener("beforeinstallprompt", function (event) {
    // Keep the browser's prompt for an explicit "Install app" action.
    event.preventDefault();
    deferredInstallPrompt = event;
    const button = document.getElementById("install-app-btn");
    if (button) button.hidden = false;
  });

  window.addEventListener("appinstalled", function () {
    deferredInstallPrompt = null;
    const button = document.getElementById("install-app-btn");
    if (button) button.hidden = true;
    toast("NutriScan AI was installed on this device.");
  });

  function canInstall() {
    return Boolean(deferredInstallPrompt);
  }

  async function promptInstall() {
    if (!deferredInstallPrompt) {
      toast("Use your browser menu and choose “Install app” or “Add to Home screen”.", "error");
      return false;
    }
    deferredInstallPrompt.prompt();
    const choice = await deferredInstallPrompt.userChoice;
    deferredInstallPrompt = null;
    const button = document.getElementById("install-app-btn");
    if (button) button.hidden = true;
    return choice && choice.outcome === "accepted";
  }

  function registerServiceWorker() {
    if (!("serviceWorker" in navigator)) return;
    if (!/^https?:$/.test(window.location.protocol)) return;
    const register = function () {
      navigator.serviceWorker.register("/service-worker.js").catch(function (error) {
        // Offline caching is an enhancement: never break the app if it fails.
        console.warn("Offline cache unavailable:", error && error.message);
      });
    };
    if (document.readyState === "complete") register();
    else window.addEventListener("load", register);
  }

  /* ---------- Android bridge --------------------------------------------- */
  function androidScannerAvailable() {
    return typeof window.NutriScanAndroid !== "undefined" &&
      typeof window.NutriScanAndroid.scanBarcode === "function";
  }

  function startBarcodeScan() {
    if (androidScannerAvailable()) {
      window.NutriScanAndroid.scanBarcode();
      return true;
    }
    return false;
  }

  // Called by the Android app after ML Kit returns a barcode.
  window.onBarcodeScanned = function onBarcodeScanned(code) {
    if (!code) return;
    window.location.href = "/analysis.html?barcode=" + encodeURIComponent(code);
  };
  window.onBarcodeScanCancelled = function onBarcodeScanCancelled() {
    toast("Barcode scan cancelled.", "error");
  };
  window.onBarcodeScanError = function onBarcodeScanError(message) {
    toast(message || "Could not scan the barcode.", "error");
  };

  registerServiceWorker();

  window.NutriScan = {
    state,
    api,
    loadConfig,
    restoreSession,
    bootProtectedPage,
    renderNav,
    signInWithGoogle,
    signInWithEmail,
    demoLogin,
    signOut,
    cacheSet,
    cacheGet,
    cacheRemove,
    clearLocalData,
    forgetCachedScan,
    clearScanCaches,
    isAuthError,
    escapeHtml,
    toast,
    confirmDialog,
    isUnscored,
    scoreColor,
    scoreBadgeClass,
    scoreRing,
    formatDate,
    setBusy,
    skeleton,
    androidScannerAvailable,
    startBarcodeScan,
    canInstall,
    promptInstall,
    ApiRequestError,
  };
})();

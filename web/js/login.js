/* Login page bootstrap (external so the CSP can forbid inline scripts). */
(function () {
  "use strict";

  /** Accept only a single-slash, root-relative, same-origin destination. */
  function safeNext(value) {
    const fallback = "/dashboard.html";
    if (typeof value !== "string" || !value) return fallback;
    // No absolute URLs, protocol-relative URLs, backslash tricks or control chars.
    if (value.charAt(0) !== "/") return fallback;
    if (value.charAt(1) === "/" || value.charAt(1) === "\\") return fallback;
    if (value.indexOf("\\") !== -1) return fallback;
    if (/[\u0000-\u001f]/.test(value)) return fallback;
    try {
      const parsed = new URL(value, window.location.origin);
      if (parsed.origin !== window.location.origin) return fallback;
      if (parsed.pathname.charAt(0) !== "/" || parsed.pathname.charAt(1) === "/") return fallback;
      if (parsed.protocol === "javascript:") return fallback;
      return parsed.pathname + parsed.search + parsed.hash;
    } catch (_) {
      return fallback;
    }
  }

  (async function () {
    const alertBox = document.getElementById("login-alert");
    const nextUrl = new URLSearchParams(window.location.search).get("next");
    const destination = safeNext(nextUrl);

    try {
      const config = await NutriScan.loadConfig();
      document.getElementById("demo-section").style.display = config.demo_mode_available ? "block" : "none";
      if (!config.supabase_url) {
        alertBox.innerHTML =
          '<div class="alert alert-warning mt-2"><strong>Sign-in is not configured</strong>' +
          "This server has no Supabase credentials. Use demo mode if available, or ask the administrator to configure Supabase.</div>";
      }
    } catch (error) {
      alertBox.innerHTML = '<div class="alert alert-danger mt-2">Could not reach the server. Check that the backend is running.</div>';
    }

    // Already signed in? Go straight through.
    try {
      const user = await NutriScan.restoreSession();
      if (user) {
        window.location.replace(destination);
        return;
      }
    } catch (_) {}

    document.getElementById("google-btn").addEventListener("click", async function () {
      const button = this;
      NutriScan.setBusy(button, true, "Redirecting…");
      try {
        await NutriScan.signInWithGoogle(destination);
      } catch (error) {
        NutriScan.setBusy(button, false);
        alertBox.innerHTML = '<div class="alert alert-danger mt-2">' + NutriScan.escapeHtml(error.message) + "</div>";
      }
    });

    document.getElementById("email-form").addEventListener("submit", async function (event) {
      event.preventDefault();
      const button = document.getElementById("email-btn");
      const email = document.getElementById("email").value.trim();
      if (!email) {
        alertBox.innerHTML = '<div class="alert alert-danger mt-2">Enter your email address first.</div>';
        return;
      }
      NutriScan.setBusy(button, true, "Sending…");
      try {
        await NutriScan.signInWithEmail(email, destination);
        alertBox.innerHTML =
          '<div class="alert alert-success mt-2"><strong>Check your inbox</strong>We sent a sign-in link to ' +
          NutriScan.escapeHtml(email) + ".</div>";
      } catch (error) {
        alertBox.innerHTML = '<div class="alert alert-danger mt-2">' + NutriScan.escapeHtml(error.message) + "</div>";
      } finally {
        NutriScan.setBusy(button, false);
      }
    });

    document.getElementById("demo-btn").addEventListener("click", async function () {
      const button = this;
      NutriScan.setBusy(button, true, "Starting demo…");
      try {
        await NutriScan.demoLogin();
        window.location.replace(destination);
      } catch (error) {
        NutriScan.setBusy(button, false);
        alertBox.innerHTML = '<div class="alert alert-danger mt-2">' + NutriScan.escapeHtml(error.message) + "</div>";
      }
    });
  })();
})();

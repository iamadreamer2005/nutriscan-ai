/* Landing page bootstrap (external so the CSP can forbid inline scripts). */
(function () {
  "use strict";

  const year = document.getElementById("year");
  if (year) year.textContent = new Date().getFullYear();

  // If a session already exists, skip the marketing page.
  (async function () {
    try {
      await NutriScan.loadConfig();
      const user = await NutriScan.restoreSession();
      if (user) window.location.replace("/dashboard.html");
    } catch (_) {
      /* landing page still works without config */
    }
  })();
})();

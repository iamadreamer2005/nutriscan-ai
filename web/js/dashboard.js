/* Dashboard: profile summary, recent scans, trend chart, product search. */
(function () {
  "use strict";
  const UI = window.NutriScan;
  let trendChart = null;

  function greetingForHour() {
    const hour = new Date().getHours();
    if (hour < 12) return "Good morning";
    if (hour < 17) return "Good afternoon";
    return "Good evening";
  }

  function renderProfileSummary(user, profile) {
    const name = (profile && profile.name) || (user && user.name) || "there";
    document.getElementById("greeting").textContent = greetingForHour() + ", " + name.split(" ")[0] + " 👋";

    const chips = [];
    if (profile && profile.dietary_preference) {
      chips.push('<span class="badge badge-green">' + UI.escapeHtml(profile.dietary_preference.replace(/_/g, " ")) + "</span>");
    }
    if (profile && profile.allergies && profile.allergies.length) {
      chips.push('<span class="badge badge-red">Allergies: ' + UI.escapeHtml(profile.allergies.join(", ")) + "</span>");
    } else {
      chips.push('<span class="badge badge-grey">No allergies recorded</span>');
    }
    (profile && profile.nutrition_goals ? profile.nutrition_goals : []).slice(0, 3).forEach(function (goal) {
      chips.push('<span class="badge badge-lime">' + UI.escapeHtml(goal.replace(/_/g, " ")) + "</span>");
    });
    if (!profile || !profile.dietary_preference) {
      chips.push('<a class="badge badge-blue" href="/profile.html">Complete your profile</a>');
    }

    const summary = document.getElementById("profile-summary");
    summary.innerHTML = chips.join(" ");
    summary.style.display = "flex";
    summary.style.gap = "0.4rem";
    summary.style.flexWrap = "wrap";
  }

  function renderRecent(items) {
    const host = document.getElementById("recent-scans");
    if (!items || !items.length) {
      host.innerHTML =
        '<div class="empty-state"><span class="emoji">🍽️</span>' +
        "<p>No scans yet. Scan a barcode or search for a product to get started.</p></div>";
      return;
    }
    host.innerHTML = items
      .slice(0, 5)
      .map(function (scan) {
        const unscored = UI.isUnscored(scan.score, {
          scored: scan.scored,
          category: scan.score_category,
        });
        return (
          '<a class="history-item" href="/analysis.html?scan=' + encodeURIComponent(scan.id) + '" style="text-decoration:none;color:inherit;">' +
          UI.scoreRing(unscored ? null : scan.score, scan.score_category, { small: true }) +
          '<span class="info"><span class="name">' + UI.escapeHtml(scan.product_name) + "</span>" +
          '<span class="meta">' + UI.escapeHtml(scan.brand || "Unknown brand") + " · " + UI.formatDate(scan.created_at) + "</span></span>" +
          '<span class="badge ' + UI.scoreBadgeClass(scan.score_category) + '">' +
          UI.escapeHtml(scan.score_category || (unscored ? "Not available" : "—")) + "</span>" +
          "</a>"
        );
      })
      .join("");
  }

  function renderStats(items) {
    document.getElementById("stat-scans").textContent = items.length;
    const scored = items.filter(function (item) {
      return !UI.isUnscored(item.score, { scored: item.scored, category: item.score_category });
    });
    const average = scored.length
      ? Math.round(scored.reduce(function (sum, item) { return sum + Number(item.score); }, 0) / scored.length)
      : "—";
    document.getElementById("stat-average").textContent = average;
    document.getElementById("stat-last").textContent = items.length ? UI.formatDate(items[0].created_at) : "—";

    const latest = items[0];
    const ring = document.getElementById("latest-score");
    if (latest && ring) {
      const unscored = UI.isUnscored(latest.score, {
        scored: latest.scored,
        category: latest.score_category,
      });
      ring.style.display = "grid";
      ring.style.setProperty("--value", unscored ? 0 : Number(latest.score));
      ring.style.setProperty("--ring-color", unscored ? "#7f8c8d" : "#a3d977");
      const valueNode = ring.querySelector(".score-value");
      if (valueNode) valueNode.textContent = unscored ? "—" : Number(latest.score);
    } else if (ring) {
      ring.style.display = "none";
    }

    const ai = document.getElementById("stat-ai");
    const config = UI.state.config || {};
    ai.textContent = config.ai_enabled ? "NVIDIA NIM" : "Rule-based fallback";
  }

  function renderTrend(items) {
    const canvas = document.getElementById("trend-chart");
    if (!canvas || typeof Chart === "undefined") return;
    // Unscored products have no value to plot; exclude them from the trend.
    const points = items
      .filter(function (item) {
        return !UI.isUnscored(item.score, { scored: item.scored, category: item.score_category });
      })
      .slice(0, 8)
      .reverse();
    const host = canvas.parentElement;
    if (trendChart) {
      trendChart.destroy();
      trendChart = null;
    }
    if (!points.length) {
      canvas.style.display = "none";
      let note = host.querySelector(".trend-empty");
      if (!note) {
        note = document.createElement("div");
        note.className = "empty-state trend-empty";
        note.innerHTML = '<span class="emoji">📈</span><p>No scored scans yet. Your score trend appears after your first scored analysis.</p>';
        host.appendChild(note);
      }
      return;
    }
    canvas.style.display = "";
    const oldNote = host.querySelector(".trend-empty");
    if (oldNote) oldNote.remove();

    trendChart = new Chart(canvas, {
      type: "line",
      data: {
        labels: points.map(function (item) { return (item.product_name || "").slice(0, 14); }),
        datasets: [{
          label: "Score",
          data: points.map(function (item) { return Number(item.score); }),
          borderColor: "#1b7f4b",
          backgroundColor: "rgba(27,127,75,0.12)",
          fill: true,
          tension: 0.35,
          pointBackgroundColor: points.map(function (item) { return UI.scoreColor(item.score); }),
          pointRadius: 5,
        }],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        scales: { y: { min: 0, max: 100, grid: { color: "#eef4f0" } }, x: { grid: { display: false } } },
        plugins: { legend: { display: false } },
      },
    });
  }

  async function loadDashboard() {
    const user = await UI.bootProtectedPage("dashboard");
    if (!user) return;
    renderProfileSummary(user, null);

    let history = [];
    let offline = false;
    try {
      const [profile, historyResponse] = await Promise.all([
        UI.api("/api/profile"),
        UI.api("/api/history?limit=50"),
      ]);
      renderProfileSummary(user, profile.profile);
      history = historyResponse.items || [];
      UI.cacheSet("history", history);
    } catch (error) {
      offline = true;
      const cached = UI.cacheGet("history");
      history = cached ? cached.value : [];
      renderRecent(history);
      renderStats(history);
      renderTrend(history);
      const host = document.getElementById("recent-scans");
      host.insertAdjacentHTML(
        "afterbegin",
        '<div class="alert alert-warning mb-2">' + (cached
          ? "You are offline. Showing cached history saved " + UI.formatDate(cached.savedAt) + "."
          : "You are offline and no cached history is available yet.") + "</div>"
      );
      return;
    }

    renderRecent(history);
    renderStats(history);
    renderTrend(history);
  }

  function wireActions() {
    const scanBtn = document.getElementById("android-scan-btn");
    if (UI.androidScannerAvailable()) {
      scanBtn.style.display = "inline-flex";
      scanBtn.addEventListener("click", function () {
        UI.startBarcodeScan();
      });
    }

    const cameraBtn = document.getElementById("camera-scan-btn");
    if (cameraBtn) {
      cameraBtn.addEventListener("click", async function () {
        UI.toast("Opening camera…");
        if (!window.NutriScanScanner) {
          try {
            await new Promise(function (resolve, reject) {
              const script = document.createElement("script");
              script.src = "/js/scanner.js?v=7";
              script.onload = resolve;
              script.onerror = reject;
              document.head.appendChild(script);
            });
          } catch (_) { /* reported below */ }
        }
        if (!window.NutriScanScanner) {
          UI.toast("Camera scanner could not load. Reload the page and try again.", "error");
          return;
        }
        UI.setBusy(cameraBtn, true, "Scanning…");
        try {
          const code = await window.NutriScanScanner.start();
          if (/^\d{8,14}$/.test(code)) {
            window.location.href = "/analysis.html?barcode=" + encodeURIComponent(code);
          } else {
            const search = document.getElementById("search-input");
            if (search) {
              document.getElementById("search-panel").style.display = "block";
              search.value = code;
              search.focus();
            }
            UI.toast("Scanned: " + code + " — check the value and search again.", "error");
          }
        } catch (error) {
          if (!error.cancelled) UI.toast(error.message || "Could not scan the code.", "error");
        } finally {
          UI.setBusy(cameraBtn, false);
        }
      });
    }

    document.getElementById("search-toggle").addEventListener("click", function () {
      const panel = document.getElementById("search-panel");
      panel.style.display = panel.style.display === "none" ? "block" : "none";
      if (panel.style.display === "block") document.getElementById("search-input").focus();
    });

    document.getElementById("barcode-form").addEventListener("submit", function (event) {
      event.preventDefault();
      const value = document.getElementById("barcode-input").value.trim();
      if (!/^\d{8,14}$/.test(value)) {
        UI.toast("Enter a barcode with 8 to 14 digits.", "error");
        return;
      }
      window.location.href = "/analysis.html?barcode=" + encodeURIComponent(value);
    });

    const searchInput = document.getElementById("search-input");
    searchInput.addEventListener("keydown", function (event) {
      if (event.key === "Enter") {
        event.preventDefault();
        runSearch();
      }
    });
    document.getElementById("search-btn").addEventListener("click", runSearch);
  }

  async function runSearch() {
    const query = document.getElementById("search-input").value.trim();
    const results = document.getElementById("search-results");
    if (query.length < 2) {
      UI.toast("Type at least 2 characters.", "error");
      return;
    }
    results.innerHTML = '<div class="skeleton skeleton-line"></div><div class="skeleton skeleton-line w-60"></div>';
    try {
      const body = await UI.api("/api/products/search?q=" + encodeURIComponent(query));
      if (!body.results.length) {
        results.innerHTML = '<div class="alert alert-warning">No products found for “' + UI.escapeHtml(query) + '”. Try a different name or <a href="/analysis.html#manual">enter nutrition manually</a>.</div>';
        return;
      }
      results.innerHTML = '<div class="result-list">' + body.results.map(function (product, index) {
        const thumb = product.image_url
          ? '<img src="' + UI.escapeHtml(product.image_url) + '" alt="" loading="lazy" />'
          : '<span class="thumb-fallback">🥫</span>';
        return '<button type="button" class="result-item" data-index="' + index + '">' + thumb +
          '<span style="flex:1;min-width:0;"><strong style="display:block;">' + UI.escapeHtml(product.name) + "</strong>" +
          '<span class="tiny muted">' + UI.escapeHtml(product.brand || "Unknown brand") + (product.barcode ? " · " + UI.escapeHtml(product.barcode) : "") + "</span></span>" +
          '<span class="badge badge-blue">Analyse</span></button>';
      }).join("") + "</div>";

      Array.prototype.forEach.call(results.querySelectorAll(".result-item"), function (button) {
        button.addEventListener("click", function () {
          const product = body.results[Number(button.dataset.index)];
          sessionStorage.setItem("nutriscan_pending_product", JSON.stringify(product));
          window.location.href = "/analysis.html?pending=1";
        });
      });
    } catch (error) {
      results.innerHTML = '<div class="alert alert-danger">' + UI.escapeHtml(error.message) + "</div>";
    }
  }

  (async function init() {
    try {
      await loadDashboard();
      wireActions();
    } catch (error) {
      UI.toast(error.message || "Could not load the dashboard.", "error");
    }
  })();
})();

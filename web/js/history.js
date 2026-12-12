/* Scan history: listing, pagination, deletion and offline cache. */
(function () {
  "use strict";
  const UI = window.NutriScan;
  const PAGE_SIZE = 25;
  let offset = 0;
  let hasMore = false;
  let items = [];
  const selectedIds = new Set();

  function updateCompareToolbar() {
    const count = document.getElementById("compare-count");
    const compareButton = document.getElementById("compare-selected");
    const clearButton = document.getElementById("clear-compare");
    if (!count || !compareButton || !clearButton) return;
    const total = selectedIds.size;
    count.textContent =
      total === 0
        ? "Tick two scans to compare them."
        : total + " of 2 selected for comparison.";
    compareButton.disabled = total !== 2;
    clearButton.disabled = total === 0;
  }

  function wireCompareSelection(host) {
    Array.prototype.forEach.call(host.querySelectorAll("[data-compare]"), function (checkbox) {
      checkbox.addEventListener("change", function () {
        const id = checkbox.dataset.compare;
        if (checkbox.checked) {
          if (selectedIds.size >= 2) {
            checkbox.checked = false;
            UI.toast("You can compare two scans at a time. Clear a selection first.", "error");
            return;
          }
          selectedIds.add(id);
        } else {
          selectedIds.delete(id);
        }
        updateCompareToolbar();
      });
    });
    updateCompareToolbar();
  }

  function renderList(list, cachedAt) {
    const host = document.getElementById("history-list");
    document.getElementById("history-count").textContent = list.length + " shown";
    if (!list.length) {
      host.innerHTML =
        '<div class="empty-state"><span class="emoji">🕘</span>' +
        "<p>No scans yet. Your analyses will appear here once you scan a product.</p>" +
        '<a class="btn btn-primary btn-sm" href="/analysis.html">Analyse a product</a></div>';
      return;
    }
    host.innerHTML = list.map(function (scan) {
      const thumb = scan.image_url
        ? '<img class="product-thumb" style="width:54px;height:54px;padding:4px;" src="' + UI.escapeHtml(scan.image_url) + '" alt="" loading="lazy" />'
        : '<div class="product-thumb placeholder" style="width:54px;height:54px;font-size:1.2rem;">🥫</div>';
      const unscored = UI.isUnscored(scan.score, {
        scored: scan.scored,
        category: scan.score_category,
      });
      return (
        '<div class="history-item">' +
        '<label class="compare-check" title="Select for comparison">' +
        '<input type="checkbox" data-compare="' + UI.escapeHtml(scan.id) + '"' +
        (selectedIds.has(scan.id) ? " checked" : "") +
        ' aria-label="Select ' + UI.escapeHtml(scan.product_name || "product") + ' for comparison" />' +
        "</label>" + thumb +
        '<div class="info"><div class="name"><a href="/analysis.html?scan=' + encodeURIComponent(scan.id) + '">' +
        UI.escapeHtml(scan.product_name) + "</a></div>" +
        '<div class="meta">' + UI.escapeHtml(scan.brand || "Unknown brand") + " · " + UI.formatDate(scan.created_at) +
        " · " + (scan.score_category || "Unscored") + " · " + (scan.completeness_pct || 0) + "% complete" +
        (scan.is_sample_data ? ' · <span class="badge badge-blue">sample</span>' : "") + "</div></div>" +
        '<div class="row" style="gap:.4rem;">' +
        UI.scoreRing(unscored ? null : scan.score, scan.score_category, { small: true }) +
        '<button class="btn btn-sm btn-danger-soft" data-delete="' + UI.escapeHtml(scan.id) + '" type="button" aria-label="Delete scan">Delete</button>' +
        "</div></div>"
      );
    }).join("") +
      (cachedAt
        ? '<p class="tiny muted mt-2">Showing a cached copy saved ' + UI.formatDate(cachedAt) + ". Reconnect and reload to refresh.</p>"
        : "");

    Array.prototype.forEach.call(host.querySelectorAll("[data-delete]"), function (button) {
      button.addEventListener("click", function () { deleteScan(button.dataset.delete, button); });
    });
    wireCompareSelection(host);
  }

  function compareSelected() {
    if (selectedIds.size !== 2) {
      UI.toast("Select exactly two scans to compare.", "error");
      return;
    }
    const ids = Array.from(selectedIds);
    window.location.href =
      "/compare.html?a=" + encodeURIComponent(ids[0]) + "&b=" + encodeURIComponent(ids[1]);
  }

  function updatePagination() {
    const container = document.getElementById("pagination");
    container.style.display = offset > 0 || hasMore ? "flex" : "none";
    document.getElementById("page-label").textContent =
      "Scans " + (items.length ? offset + 1 + "–" + (offset + items.length) : "0");
    document.getElementById("prev-page").disabled = offset === 0;
    document.getElementById("next-page").disabled = !hasMore;
  }

  async function load() {
    const alertBox = document.getElementById("history-alert");
    try {
      const body = await UI.api("/api/history?limit=" + PAGE_SIZE + "&offset=" + offset);
      items = body.items || [];
      hasMore = Boolean(body.has_more);
      if (offset === 0) UI.cacheSet("history", items);
      alertBox.innerHTML = "";
      renderList(items);
      updatePagination();
    } catch (error) {
      const cached = UI.cacheGet("history");
      if (cached) {
        const cachedItems = offset === 0 ? cached.value : cached.value.slice(offset, offset + PAGE_SIZE);
        renderList(cachedItems, cached.savedAt);
        alertBox.innerHTML =
          '<div class="alert alert-warning"><strong>Offline / cached</strong>' +
          "Could not reach the server. Deleting scans requires a connection. Older pages may be unavailable offline.</div>";
      } else {
        document.getElementById("history-list").innerHTML =
          '<div class="empty-state"><span class="emoji">📡</span><p>' + UI.escapeHtml(error.message) + "</p></div>";
      }
    }
  }

  async function deleteScan(id, button) {
    const confirmed = await UI.confirmDialog({
      title: "Delete this scan?",
      message: "The saved analysis will be permanently removed.",
      confirmLabel: "Delete",
      danger: true,
    });
    if (!confirmed) return;
    UI.setBusy(button, true, "");
    try {
      await UI.api("/api/history/" + encodeURIComponent(id), { method: "DELETE" });
      UI.forgetCachedScan(id);
      selectedIds.delete(id);
      updateCompareToolbar();
      UI.toast("Scan deleted.");
      await load();
    } catch (error) {
      UI.setBusy(button, false);
      UI.toast(error.message, "error");
    }
  }

  async function clearHistory() {
    const confirmed = await UI.confirmDialog({
      title: "Clear all history?",
      message: "All saved scans for your account will be permanently deleted. This cannot be undone.",
      confirmLabel: "Clear everything",
      danger: true,
    });
    if (!confirmed) return;
    const button = document.getElementById("clear-history");
    UI.setBusy(button, true, "Clearing…");
    try {
      const body = await UI.api("/api/history", { method: "DELETE" });
      UI.clearScanCaches();
      selectedIds.clear();
      updateCompareToolbar();
      UI.toast("Deleted " + body.count + " scan(s).");
      offset = 0;
      hasMore = false;
      await load();
    } catch (error) {
      UI.toast(error.message, "error");
    } finally {
      UI.setBusy(button, false);
    }
  }

  (async function init() {
    try {
      const user = await UI.bootProtectedPage("history");
      if (!user) return;
      document.getElementById("clear-history").addEventListener("click", clearHistory);
      document.getElementById("compare-selected").addEventListener("click", compareSelected);
      document.getElementById("clear-compare").addEventListener("click", function () {
        selectedIds.clear();
        renderList(items);
      });
      document.getElementById("prev-page").addEventListener("click", function () {
        offset = Math.max(0, offset - PAGE_SIZE);
        load();
        window.scrollTo({ top: 0, behavior: "smooth" });
      });
      document.getElementById("next-page").addEventListener("click", function () {
        offset += PAGE_SIZE;
        load();
        window.scrollTo({ top: 0, behavior: "smooth" });
      });
      await load();
    } catch (error) {
      UI.toast(error.message || "Could not load history.", "error");
    }
  })();
})();

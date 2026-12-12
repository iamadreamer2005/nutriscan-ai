/* Compare two saved assessments side by side. */
(function () {
  "use strict";
  const UI = window.NutriScan;
  let historyItems = [];
  let current = null;

  const METRICS = [
    { key: "score", label: "Nutrition score", unit: "/100", higher: true },
    { key: "completeness_pct", label: "Data completeness", unit: "%", higher: true },
    { key: "energy_kcal", label: "Energy", unit: "kcal", higher: false },
    { key: "sugars_g", label: "Sugars", unit: "g", higher: false },
    { key: "saturated_fat_g", label: "Saturated fat", unit: "g", higher: false },
    { key: "sodium_mg", label: "Sodium", unit: "mg", higher: false },
    { key: "fiber_g", label: "Dietary fibre", unit: "g", higher: true },
    { key: "protein_g", label: "Protein", unit: "g", higher: true },
  ];

  function selectA() { return document.getElementById("compare-a"); }
  function selectB() { return document.getElementById("compare-b"); }

  function optionFor(item) {
    const name = item.product_name || "Unknown product";
    const brand = item.brand ? " — " + item.brand : "";
    return (
      '<option value="' + UI.escapeHtml(item.id) + '">' +
      UI.escapeHtml(name + brand + " · " + UI.formatDate(item.created_at)) +
      "</option>"
    );
  }

  function fillSelect(select, placeholder) {
    const options = ['<option value="">' + UI.escapeHtml(placeholder) + "</option>"]
      .concat(historyItems.map(optionFor));
    select.innerHTML = options.join("");
  }

  function rawScore(source) {
    if (!source) return undefined;
    if (source.score && typeof source.score === "object") return source.score.score;
    return source.score;
  }

  function scoreCategory(source) {
    if (!source) return "";
    const nested = source.score && typeof source.score === "object" ? source.score : {};
    return source.score_category || nested.category || "";
  }

  function scoreIsMissing(source) {
    if (!source) return true;
    const nested = source.score && typeof source.score === "object" ? source.score : {};
    const scored = source.scored !== undefined ? source.scored : nested.scored;
    return UI.isUnscored(rawScore(source), { scored: scored, category: scoreCategory(source) });
  }

  function normalized(item) {
    if (!item) return null;
    const product = item.product || {};
    const nutrition = item.nutrition || product.nutrition || {};
    return {
      id: item.id,
      product_name: item.product_name || product.name || "Unknown product",
      brand: item.brand || product.brand || "",
      image_url: item.image_url || product.image_url || "",
      created_at: item.created_at,
      score: scoreIsMissing(item) ? null : Number(rawScore(item)),
      score_category: scoreCategory(item),
      completeness_pct:
        typeof item.completeness_pct === "number" ? item.completeness_pct : null,
      generated_by: item.generated_by || "",
      is_sample_data: Boolean(item.is_sample_data),
      nutrition: nutrition,
      ingredients_text: product.ingredients_text || item.ingredients_text || "",
      allergens: product.allergens || item.allergens || [],
      nutrition_per: product.nutrition_per || item.nutrition_per || "100g",
    };
  }

  function valueFor(item, metric) {
    if (!item) return null;
    if (metric.key === "score") return item.score;
    if (metric.key === "completeness_pct") return item.completeness_pct;
    const value = (item.nutrition || {})[metric.key];
    return typeof value === "number" ? value : null;
  }

  function buildRows(items) {
    return METRICS.map(function (metric) {
      const values = items.map(function (item) { return valueFor(item, metric); });
      let betterIndex = null;
      if (values[0] !== null && values[1] !== null && values[0] !== values[1]) {
        betterIndex = metric.higher
          ? values[0] > values[1] ? 0 : 1
          : values[0] < values[1] ? 0 : 1;
      }
      return {
        key: metric.key,
        label: metric.label,
        unit: metric.unit,
        values: values,
        better_index: betterIndex,
      };
    });
  }

  function unitLabel(item) {
    return item.nutrition_per === "100ml" ? "100 ml" : "100 g";
  }

  function renderHeader(item, index) {
    const thumb = item.image_url
      ? '<img class="product-thumb" src="' + UI.escapeHtml(item.image_url) + '" alt="" loading="lazy" />'
      : '<div class="product-thumb placeholder">🥫</div>';
    return (
      '<div class="compare-product">' + thumb +
      '<div style="flex:1;min-width:0;">' +
      '<div class="tiny muted">Product ' + (index === 0 ? "A" : "B") + "</div>" +
      '<h3 style="margin:.1rem 0;">' + UI.escapeHtml(item.product_name) + "</h3>" +
      '<p class="muted tiny mb-0">' + UI.escapeHtml(item.brand || "Brand unavailable") + "</p>" +
      '<div class="row mt-1">' +
      '<span class="badge ' + UI.scoreBadgeClass(item.score_category) + '">' +
      UI.escapeHtml(item.score_category || "Unscored") + "</span>" +
      (item.is_sample_data ? '<span class="badge badge-blue">Sample data</span>' : "") +
      "</div></div>" +
      '<div class="center">' + UI.scoreRing(item.score, item.score_category, { small: true }) + "</div>" +
      "</div>"
    );
  }

  function renderRows(rows) {
    return (
      '<div style="overflow-x:auto;">' +
      '<table class="compare-table"><thead><tr>' +
      '<th scope="col">Measure</th><th scope="col" class="center">Product A</th><th scope="col" class="center">Product B</th>' +
      "</tr></thead><tbody>" +
      rows.map(function (row) {
        return '<tr><th scope="row">' + UI.escapeHtml(row.label) + "</th>" +
          row.values.map(function (value, index) {
            const better = row.better_index === index ? ' class="better"' : "";
            const text = value === null || value === undefined
              ? '<span class="muted">Not available</span>'
              : UI.escapeHtml(value) + " " + UI.escapeHtml(row.unit);
            return "<td" + better + ">" + text +
              (row.better_index === index ? ' <span class="tiny better-tag">better</span>' : "") + "</td>";
          }).join("") +
          "</tr>";
      }).join("") +
      "</tbody></table></div>"
    );
  }

  function renderIngredients(items) {
    return (
      '<div class="grid-2" style="gap:1rem;">' +
      items.map(function (item, index) {
        const allergens = (item.allergens || []).length
          ? '<div class="alert alert-amber tiny" style="margin-top:.6rem;"><strong>Declared allergens:</strong> ' +
            UI.escapeHtml(item.allergens.join(", ")) + "</div>"
          : '<p class="tiny muted" style="margin-top:.6rem;"><strong>Declared allergens:</strong> none listed. This does not prove the product is allergen-free.</p>';
        return '<div><p class="label">Product ' + (index === 0 ? "A" : "B") + "</p>" +
          "<p class=\"tiny\" style=\"line-height:1.5;\">" +
          (item.ingredients_text ? UI.escapeHtml(item.ingredients_text) : '<span class="muted">Ingredient list not available.</span>') +
          "</p>" + allergens + "</div>";
      }).join("") +
      "</div>"
    );
  }

  function render(payload, options) {
    current = payload;
    const items = payload.items.map(normalized);
    const rows = payload.rows || buildRows(items);
    const root = document.getElementById("compare-root");
    const alertBox = document.getElementById("compare-alert");

    alertBox.innerHTML = options && options.cached
      ? '<div class="alert alert-warning"><strong>Cached comparison</strong>You are offline, so this comparison uses assessments saved on this device. It is not a fresh verification.</div>'
      : "";

    root.innerHTML =
      '<section class="card card-lg"><div class="grid-2" style="gap:1rem;">' +
      items.map(renderHeader).join("") + "</div></section>" +
      '<section class="card mt-2"><div class="card-title"><h3>Side-by-side values</h3>' +
      '<span class="tiny muted">Per ' + UI.escapeHtml(unitLabel(items[0])) + "</span></div>" +
      renderRows(rows) +
      '<p class="tiny muted mt-2 mb-0">“Better” marks the more favourable value for that measure only. It does not make the whole product a better choice for you; read the personal suitability section of each assessment.</p>' +
      "</section>" +
      '<section class="card mt-2"><div class="card-title"><h3>Ingredients and declared allergens</h3></div>' +
      renderIngredients(items) + "</section>" +
      '<div class="row mt-2">' +
      items.map(function (item, index) {
        return '<a class="btn btn-secondary" href="/analysis.html?scan=' + encodeURIComponent(item.id) + '">Open full assessment ' + (index === 0 ? "A" : "B") + "</a>";
      }).join("") +
      "</div>";

    const url = new URL(window.location.href);
    url.searchParams.set("a", items[0].id);
    url.searchParams.set("b", items[1].id);
    window.history.replaceState(null, "", url.toString());
  }

  function renderError(message) {
    document.getElementById("compare-alert").innerHTML = "";
    document.getElementById("compare-root").innerHTML =
      '<div class="empty-state"><span class="emoji">⚠️</span><p>' + UI.escapeHtml(message) + "</p></div>";
  }

  function cachedScan(id) {
    const entry = UI.cacheGet("scan:" + id);
    if (!entry) return null;
    const value = entry.value || {};
    const product = value.product || {};
    const scoreSnapshot = value.score && typeof value.score === "object" ? value.score : {};
    return {
      id: id,
      product_name: product.name,
      brand: product.brand,
      image_url: product.image_url,
      created_at: value.created_at,
      score: scoreIsMissing(value) ? null : Number(rawScore(value)),
      score_category: scoreCategory(value),
      completeness_pct: scoreSnapshot.completeness_pct,
      generated_by: (value.analysis || {}).generated_by,
      is_sample_data: value.is_sample_data,
      nutrition: product.nutrition || {},
      ingredients_text: product.ingredients_text,
      allergens: product.allergens || [],
      nutrition_per: product.nutrition_per,
    };
  }

  async function runComparison() {
    const a = selectA().value;
    const b = selectB().value;
    const button = document.getElementById("compare-btn");

    if (!a || !b) {
      UI.toast("Choose two assessments to compare.", "error");
      return;
    }
    if (a === b) {
      UI.toast("Choose two different assessments.", "error");
      return;
    }

    UI.setBusy(button, true, "Comparing…");
    try {
      const body = await UI.api("/api/compare", {
        method: "POST",
        body: JSON.stringify({ ids: [a, b] }),
      });
      render(body, {});
    } catch (error) {
      const first = cachedScan(a);
      const second = cachedScan(b);
      if (first && second) {
        const items = [first, second];
        render({ items: items, rows: buildRows(items) }, { cached: true });
      } else {
        renderError(
          error.offline
            ? "You are offline and both assessments are not cached on this device. Reconnect to compare them."
            : error.message
        );
      }
    } finally {
      UI.setBusy(button, false);
    }
  }

  function updateButton() {
    const a = selectA().value;
    const b = selectB().value;
    document.getElementById("compare-btn").disabled = !a || !b || a === b;
  }

  async function loadHistory() {
    const count = document.getElementById("compare-count");
    try {
      const body = await UI.api("/api/history?limit=100&offset=0");
      historyItems = body.items || [];
      UI.cacheSet("history", historyItems);
    } catch (error) {
      const cached = UI.cacheGet("history");
      historyItems = cached ? cached.value || [] : [];
      if (!historyItems.length) {
        count.textContent = "No saved scans available.";
        renderError(
          error.offline
            ? "You are offline and no cached history is available on this device."
            : error.message
        );
        return;
      }
    }

    count.textContent = historyItems.length + " saved scan(s)";
    fillSelect(selectA(), "Choose product A");
    fillSelect(selectB(), "Choose product B");

    const params = new URLSearchParams(window.location.search);
    const a = params.get("a");
    const b = params.get("b");
    const hasOption = function (select, value) {
      return Array.prototype.some.call(select.options, function (option) {
        return option.value === value;
      });
    };
    if (a && hasOption(selectA(), a)) selectA().value = a;
    if (b && hasOption(selectB(), b)) selectB().value = b;

    updateButton();
    if (selectA().value && selectB().value && selectA().value !== selectB().value) {
      await runComparison();
    }
  }

  (async function init() {
    try {
      const user = await UI.bootProtectedPage("compare");
      if (!user) return;
      selectA().addEventListener("change", updateButton);
      selectB().addEventListener("change", updateButton);
      document.getElementById("compare-btn").addEventListener("click", runComparison);
      await loadHistory();
    } catch (error) {
      UI.toast(error.message || "Could not load the compare page.", "error");
    }
  })();
})();

/* Product analysis page: barcode lookup, search, manual entry and rendering. */
(function () {
  "use strict";
  const UI = window.NutriScan;
  const charts = { macros: null, key: null };

  const FIELD_LABELS = {
    energy_kcal: "Energy",
    fat_g: "Total fat",
    saturated_fat_g: "Saturated fat",
    carbohydrates_g: "Carbohydrates",
    sugars_g: "Sugars",
    protein_g: "Protein",
    fiber_g: "Dietary fibre",
    sodium_mg: "Sodium",
    salt_g: "Salt",
    fruits_veg_legumes_pct: "Fruit / vegetable / legume content",
  };
  const UNITS = {
    energy_kcal: "kcal",
    fat_g: "g",
    saturated_fat_g: "g",
    carbohydrates_g: "g",
    sugars_g: "g",
    protein_g: "g",
    fiber_g: "g",
    sodium_mg: "mg",
    salt_g: "g",
    fruits_veg_legumes_pct: "%",
  };

  function fmt(value, field) {
    if (value === null || value === undefined) return '<span class="muted">Not available</span>';
    return UI.escapeHtml(value) + " " + (UNITS[field] || "");
  }

  function status(html) {
    document.getElementById("analysis-status").innerHTML = html;
  }

  function skeletonPage() {
    document.getElementById("analysis-root").innerHTML =
      '<section class="card card-lg"><div class="skeleton skeleton-line w-40"></div>' +
      '<div class="skeleton skeleton-line w-60"></div>' +
      '<div class="skeleton" style="height:120px;margin-top:1rem;"></div>' +
      '<div class="skeleton skeleton-line mt-2"></div></section>';
  }

  /* ---------- Data loading ---------- */
  async function analyzeBarcode(barcode) {
    status("");
    skeletonPage();
    try {
      const result = await UI.api("/api/analyze", {
        method: "POST",
        body: JSON.stringify({ barcode: barcode }),
      });
      UI.cacheSet("scan:" + result.scan_id, result);
      renderAnalysis(result, {});
    } catch (error) {
      document.getElementById("analysis-root").innerHTML = "";
      if (error.code === "product_not_found") {
        status(
          '<div class="alert alert-warning"><strong>Product not found</strong>' +
          UI.escapeHtml(error.message) + ' <a href="#manual" id="go-manual">Enter nutrition manually</a>.</div>'
        );
        const link = document.getElementById("go-manual");
        if (link) link.addEventListener("click", function (event) { event.preventDefault(); showTab("manual"); });
      } else {
        status('<div class="alert alert-danger">' + UI.escapeHtml(error.message) + "</div>");
      }
      document.getElementById("input-panel").style.display = "block";
    }
  }

  async function analyzeProduct(product) {
    status("");
    skeletonPage();
    try {
      const result = await UI.api("/api/analyze", {
        method: "POST",
        body: JSON.stringify({ product: product }),
      });
      UI.cacheSet("scan:" + result.scan_id, result);
      renderAnalysis(result, {});
    } catch (error) {
      document.getElementById("analysis-root").innerHTML = "";
      status('<div class="alert alert-danger">' + UI.escapeHtml(error.message) + "</div>");
      document.getElementById("input-panel").style.display = "block";
    }
  }

  async function loadScan(scanId) {
    document.getElementById("input-panel").style.display = "none";
    skeletonPage();
    try {
      const body = await UI.api("/api/history/" + encodeURIComponent(scanId));
      const scan = body.scan;
      const result = {
        product: scan.product_snapshot,
        score: scan.score_snapshot,
        analysis: scan.analysis_snapshot,
        guidance: body.guidance || null,
        scan_id: scan.id,
        created_at: scan.created_at,
        is_sample_data: scan.is_sample_data,
        source: "saved scan",
      };
      UI.cacheSet("scan:" + scanId, result);
      renderAnalysis(result, {});
    } catch (error) {
      const cached = UI.cacheGet("scan:" + scanId);
      if (cached) {
        document.getElementById("analysis-root").innerHTML = "";
        renderAnalysis(cached.value, { cachedAt: cached.savedAt, offline: true });
      } else {
        document.getElementById("analysis-root").innerHTML = "";
        status(
          '<div class="alert alert-danger">' +
          (error.offline ? "You are offline and this scan is not cached on this device." : UI.escapeHtml(error.message)) +
          "</div>"
        );
      }
    }
  }

  /* ---------- Rendering ---------- */
  function badgeForGeneratedBy(analysis) {
    if (!analysis) return "";
    if (analysis.generated_by === "nvidia_nim") {
      return '<span class="badge badge-blue">🤖 AI-generated · NVIDIA NIM</span>';
    }
    return '<span class="badge badge-grey">⚙️ Rule-based analysis (AI unavailable)</span>';
  }

  function verdictBadge(verdict) {
    const map = {
      suitable: ["badge-green", "Suitable for your profile"],
      caution: ["badge-amber", "Use with caution"],
      unsuitable: ["badge-red", "Not suitable for your profile"],
      insufficient_data: ["badge-grey", "Not enough data to judge"],
    };
    const entry = map[verdict] || map.insufficient_data;
    return '<span class="badge ' + entry[0] + '">' + entry[1] + "</span>";
  }

  function renderProductHeader(result) {
    const product = result.product || {};
    const score = result.score || {};
    const unscored = UI.isUnscored(score.score, { scored: score.scored, category: score.category });
    const thumb = product.image_url
      ? '<img class="product-thumb" src="' + UI.escapeHtml(product.image_url) + '" alt="' + UI.escapeHtml(product.name) + '" loading="lazy" />'
      : '<div class="product-thumb placeholder">🥫</div>';
    const meta = [];
    if (product.barcode) meta.push("Barcode " + UI.escapeHtml(product.barcode));
    if (product.quantity) meta.push(UI.escapeHtml(product.quantity));
    if (product.nutrition_source) meta.push("Data: " + UI.escapeHtml(product.nutrition_source));
    if (result.created_at) meta.push("Analysed " + UI.formatDate(result.created_at));

    return (
      '<section class="card card-lg"><div class="spread" style="align-items:flex-start;gap:1.2rem;flex-wrap:wrap;">' +
      '<div class="product-head">' + thumb +
      "<div><h1 style=\"font-size:clamp(1.4rem,3vw,1.9rem);margin-bottom:.15rem;\">" + UI.escapeHtml(product.name || "Unknown product") + "</h1>" +
      '<p class="muted mb-0">' + UI.escapeHtml(product.brand || "Brand unavailable") + "</p>" +
      '<div class="product-meta">' + meta.map(function (item) { return "<span>" + item + "</span>"; }).join("") + "</div>" +
      '<div class="row mt-1">' + badgeForGeneratedBy(result.analysis) +
      '<span class="badge ' + UI.scoreBadgeClass(score.category) + '">' + UI.escapeHtml(score.category || "Unscored") + "</span>" +
      (result.is_sample_data ? '<span class="badge badge-blue">Sample data</span>' : "") +
      "</div></div></div>" +
      '<div class="center">' + UI.scoreRing(score.score, score.category, { scored: score.scored }) +
      '<div class="tiny muted mt-1">' + (unscored ? "Not scoreable" : "Nutrition score") + "</div></div>" +
      "</div></section>"
    );
  }

  function renderScoreCard(score) {
    const missing = (score.missing_fields || []).map(function (field) {
      return FIELD_LABELS[field] || field;
    });
    const unscored = UI.isUnscored(score.score, { scored: score.scored, category: score.category });
    const confidence = score.confidence || "low";
    const confidenceBadge =
      confidence === "high" ? "badge-green" : confidence === "medium" ? "badge-amber" : "badge-red";

    const rows = [];
    const negative = (score.breakdown || {}).negative || {};
    const positive = (score.breakdown || {}).positive || {};
    Object.keys(negative).forEach(function (key) {
      rows.push({
        label: FIELD_LABELS[key] || key,
        value: negative[key].value + " " + UNITS[key],
        points: negative[key].points,
        type: "negative",
      });
    });
    Object.keys(positive).forEach(function (key) {
      rows.push({
        label: FIELD_LABELS[key] || key,
        value: positive[key].value + " " + UNITS[key],
        points: positive[key].points,
        type: "positive",
      });
    });

    return (
      '<section class="card"><div class="card-title"><h3>Score details</h3>' +
      '<span class="badge ' + confidenceBadge + '">' + UI.escapeHtml(confidence) + " confidence</span></div>" +
      '<div class="spread"><span class="muted">Data completeness</span><strong>' + (score.completeness_pct || 0) + "%</strong></div>" +
      '<div style="background:#eef4f0;border-radius:999px;height:9px;margin:.4rem 0 1rem;overflow:hidden;">' +
      '<div style="height:100%;width:' + Math.max(2, Math.min(100, score.completeness_pct || 0)) + '%;background:var(--green-500);"></div></div>' +
      (unscored
        ? '<div class="alert alert-warning">This product could not be scored because the key nutrition values are missing.</div>'
        : '<div class="spread mb-0" style="margin-bottom:.6rem;"><span class="muted tiny">Negative points</span><strong>' + (score.negative_points || 0) + " − positives " + (score.positive_points || 0) + " = " + (score.net_points || 0) + "</strong></div>") +
      (rows.length
        ? '<div style="overflow-x:auto;"><table style="width:100%;border-collapse:collapse;font-size:.86rem;">' +
          '<thead><tr><th style="text-align:left;padding:.4rem 0;color:var(--muted);font-weight:600;">Component</th>' +
          '<th style="text-align:right;padding:.4rem .4rem;color:var(--muted);font-weight:600;">Per 100</th>' +
          '<th style="text-align:right;padding:.4rem 0;color:var(--muted);font-weight:600;">Points</th></tr></thead><tbody>' +
          rows.map(function (row) {
            return "<tr><td style=\"padding:.4rem 0;border-top:1px solid var(--line);\">" + UI.escapeHtml(row.label) +
              '</td><td style="text-align:right;padding:.4rem;border-top:1px solid var(--line);">' + UI.escapeHtml(row.value) +
              '</td><td style="text-align:right;padding:.4rem 0;border-top:1px solid var(--line);font-weight:700;color:' +
              (row.type === "positive" ? "var(--green-600)" : "var(--danger)") + ';">' + row.points + "</td></tr>";
          }).join("") +
          "</tbody></table></div>"
        : "") +
      (missing.length
        ? '<div class="alert alert-warning mt-2"><strong>Missing data (not treated as zero)</strong>' + UI.escapeHtml(missing.join(", ")) + "</div>"
        : '<p class="tiny muted mt-2 mb-0">All tracked nutrition fields were available.</p>') +
      (score.notes && score.notes.length
        ? '<ul class="list-check neutral tiny mt-2" style="padding-left:0;">' +
          score.notes.map(function (note) { return "<li>" + UI.escapeHtml(note) + "</li>"; }).join("") + "</ul>"
        : "") +
      "</section>"
    );
  }

  function renderNutritionCard(product) {
    const nutrition = product.nutrition || {};
    const keys = ["energy_kcal", "fat_g", "saturated_fat_g", "carbohydrates_g", "sugars_g", "protein_g", "fiber_g", "sodium_mg"];
    return (
      '<section class="card"><div class="card-title"><h3>Nutrition facts</h3>' +
      '<span class="tiny muted">Per ' + (product.nutrition_per === "100ml" ? "100 ml" : "100 g") + "</span></div>" +
      '<div class="nutrition-grid">' +
      keys.map(function (key) {
        return '<div class="nutrition-item"><div class="label">' + UI.escapeHtml(FIELD_LABELS[key]) + "</div>" +
          '<div class="value">' + fmt(nutrition[key], key) + "</div></div>";
      }).join("") +
      "</div>" +
      (product.serving_size ? '<p class="tiny muted mt-2 mb-0">Serving size on pack: ' + UI.escapeHtml(product.serving_size) + ". Values above are per 100 g/ml, not per serving.</p>" : "") +
      "</section>"
    );
  }

  function renderChartsCard(product) {
    return (
      '<section class="card"><div class="card-title"><h3>Nutrition visualisation</h3>' +
      '<span class="tiny muted">Per ' + (product.nutrition_per === "100ml" ? "100 ml" : "100 g") + "</span></div>" +
      '<div class="grid-2" style="gap:1rem;">' +
      '<div><p class="tiny muted center mb-0">Macronutrient split (g)</p><div class="chart-box"><canvas id="macros-chart" role="img" aria-label="Macronutrient chart"></canvas></div></div>' +
      '<div><p class="tiny muted center mb-0">Nutrients to watch (g)</p><div class="chart-box"><canvas id="key-chart" role="img" aria-label="Key nutrient chart"></canvas></div></div>' +
      "</div></section>"
    );
  }

  function sectionCard(title, bodyHtml) {
    return '<section class="card"><div class="card-title"><h3>' + UI.escapeHtml(title) + "</h3></div>" + bodyHtml + "</section>";
  }

  function listOrEmpty(list, emptyText, className) {
    if (!list || !list.length) return '<p class="muted tiny mb-0">' + UI.escapeHtml(emptyText) + "</p>";
    return '<ul class="list-check ' + (className || "") + '">' +
      list.map(function (item) { return "<li>" + UI.escapeHtml(item) + "</li>"; }).join("") + "</ul>";
  }

  function renderAnalysis(result, options) {
    const product = result.product || {};
    const score = result.score || {};
    const analysis = result.analysis || {};
    const guidance = result.guidance || {};
    const nutrition = analysis.nutrition_analysis || {};
    const ingredient = analysis.ingredient_analysis || {};
    const suitability = analysis.personal_suitability || {};
    const recommendation = analysis.recommendation || {};
    const critical = analysis.critical_review || {};
    const council = analysis.council_summary || {};

    if (options.offline || options.cachedAt) {
      status(
        '<div class="alert alert-warning"><strong>Cached result</strong>Showing information saved on ' +
        UI.formatDate(options.cachedAt) + ". It may be out of date and is not a fresh verification.</div>"
      );
    } else {
      status("");
    }

    const parts = [renderProductHeader(result)];

    parts.push(
      '<div class="grid-2" style="gap:1rem;align-items:start;">' +
      renderScoreCard(score) + renderNutritionCard(product) + "</div>"
    );

    parts.push(renderChartsCard(product));

    if (council.headline || (council.key_observations || []).length) {
      parts.push(
        sectionCard(
          "Reviewer council summary",
          '<div class="council-headline">' + (UI.escapeHtml(council.headline) || '<span class="muted">No headline available.</span>') + "</div>" +
          ((council.key_observations || []).length
            ? '<p class="label mt-2">Key observations</p>' + listOrEmpty(council.key_observations, "", "neutral")
            : "") +
          ((council.practical_observations || []).length
            ? '<div class="alert alert-info mt-2"><strong>Practical observations</strong>' +
              council.practical_observations.map(function (item) { return "<div>" + UI.escapeHtml(item) + "</div>"; }).join("") + "</div>"
            : "") +
          (council.bottom_line
            ? '<p class="mt-2 mb-0"><strong>Bottom line:</strong> ' + UI.escapeHtml(council.bottom_line) + "</p>"
            : "")
        )
      );
    }

    parts.push(
      sectionCard(
        "Nutrition analysis",
        '<p>' + (UI.escapeHtml(nutrition.summary) || '<span class="muted">No summary available.</span>') + "</p>" +
        '<div class="grid-2" style="gap:1rem;">' +
        "<div><p class=\"label\">Highlights</p>" + listOrEmpty(nutrition.highlights, "No notable highlights.", "") + "</div>" +
        "<div><p class=\"label\">Concerns</p>" + listOrEmpty(nutrition.concerns, "No nutritional concerns flagged.", "negative") + "</div>" +
        "</div>" +
        '<p class="tiny muted mt-2 mb-0">Ingredients on label: ' +
        (product.ingredients_text ? UI.escapeHtml(product.ingredients_text) : "not available") + "</p>"
      )
    );

    parts.push(
      sectionCard(
        "Ingredient analysis",
        '<div class="row mb-0" style="margin-bottom:.8rem;">' +
        '<span class="badge badge-grey">Processing: ' + UI.escapeHtml(ingredient.processing_level || "unknown") + "</span>" +
        (product.allergens && product.allergens.length
          ? '<span class="badge badge-amber">Allergens: ' + UI.escapeHtml(product.allergens.join(", ")) + "</span>"
          : '<span class="badge badge-green">No allergens listed</span>') +
        "</div>" +
        "<p>" + (UI.escapeHtml(ingredient.summary) || '<span class="muted">No ingredient summary available.</span>') + "</p>" +
        '<div class="grid-2" style="gap:1rem;">' +
        "<div><p class=\"label\">Notable ingredients</p>" + listOrEmpty(ingredient.notable_ingredients, "None flagged.", "neutral") + "</div>" +
        "<div><p class=\"label\">Ingredient concerns</p>" + listOrEmpty(ingredient.concerns, "None flagged.", "negative") + "</div>" +
        "</div>"
      )
    );

    parts.push(
      sectionCard(
        "Personal suitability",
        '<div class="row" style="margin-bottom:.7rem;">' + verdictBadge(suitability.verdict) +
        '<span class="badge badge-grey">Based on your saved profile</span></div>' +
        "<p>" + (UI.escapeHtml(suitability.explanation) || '<span class="muted">No suitability explanation available.</span>') + "</p>" +
        (suitability.allergy_notes && suitability.allergy_notes.length
          ? '<div class="alert alert-danger"><strong>Allergy / diet notes</strong>' +
            suitability.allergy_notes.map(function (note) { return "<div>" + UI.escapeHtml(note) + "</div>"; }).join("") + "</div>"
          : "") +
        (suitability.goal_notes && suitability.goal_notes.length
          ? '<ul class="list-check mt-2">' +
            suitability.goal_notes.map(function (note) { return "<li>" + UI.escapeHtml(note) + "</li>"; }).join("") + "</ul>"
          : "")
      )
    );

    parts.push(
      sectionCard(
        analysis.generated_by === "nvidia_nim"
          ? "AI recommendation — reviewer council"
          : "Rule-based recommendation",
        "<p>" + (UI.escapeHtml(recommendation.overall) || '<span class="muted">No overall assessment available.</span>') + "</p>" +
        '<div class="grid-2" style="gap:1rem;">' +
        "<div><p class=\"label\">Advantages</p>" + listOrEmpty(recommendation.advantages, "None identified.", "") + "</div>" +
        "<div><p class=\"label\">Disadvantages</p>" + listOrEmpty(recommendation.disadvantages, "None identified.", "negative") + "</div>" +
        "</div>" +
        (recommendation.alternatives && recommendation.alternatives.length
          ? '<p class="label mt-2">Possible alternatives</p><ul class="list-check neutral">' +
            recommendation.alternatives.map(function (item) { return "<li>" + UI.escapeHtml(item) + "</li>"; }).join("") + "</ul>"
          : "") +
        (recommendation.consumption_guidance
          ? '<div class="alert alert-info mt-2"><strong>Practical guidance</strong>' + UI.escapeHtml(recommendation.consumption_guidance) + "</div>"
          : "") +
        (recommendation.conclusion
          ? '<p class="mt-2 mb-0"><strong>Conclusion:</strong> ' + UI.escapeHtml(recommendation.conclusion) + "</p>"
          : "")
      )
    );

    parts.push(
      sectionCard(
        "Critical review",
        '<p class="muted tiny">What this analysis cannot tell you. The critical reviewer checks for missing data, uncertainty and overclaims.</p>' +
        '<div class="reviewer-grid">' +
        '<div><p class="label">Missing information</p>' + listOrEmpty(critical.missing_information, "No missing information was flagged.", "neutral") + "</div>" +
        '<div><p class="label">Uncertainties</p>' + listOrEmpty(critical.uncertainties, "No uncertainties were flagged.", "neutral") + "</div>" +
        '<div><p class="label">Overclaim risks</p>' + listOrEmpty(critical.overclaim_risks, "No overclaim risks were flagged.", "negative") + "</div>" +
        '<div><p class="label">Limitations</p>' + listOrEmpty(critical.limitations, "No limitations were recorded.", "neutral") + "</div>" +
        "</div>"
      )
    );

    parts.push(
      '<section class="card"><div class="card-title"><h3>Guidance sources & disclaimer</h3></div>' +
      (guidance.references && guidance.references.length
        ? '<ul class="list-check neutral">' + guidance.references.map(function (ref) {
            return "<li><strong>" + UI.escapeHtml(ref.source) + "</strong> — " + UI.escapeHtml(ref.title) +
              " (" + UI.escapeHtml(ref.effective) +
              (ref.retrieved ? "; retrieved " + UI.escapeHtml(ref.retrieved) : "") + "). " +
              UI.escapeHtml(ref.note) + "</li>";
          }).join("") + "</ul>"
        : '<p class="muted tiny">Guidance references are not available in this cached copy.</p>') +
      (guidance.score_method
        ? '<div class="alert alert-info mt-2"><strong>How the score is calculated</strong>' + UI.escapeHtml(guidance.score_method) + "</div>"
        : "") +
      '<p class="disclaimer mt-2 mb-0">' + UI.escapeHtml(analysis.disclaimer || guidance.disclaimer || "") + "</p>" +
      '<div class="row mt-3">' +
      '<a class="btn btn-primary" href="/analysis.html">Analyse another product</a>' +
      '<a class="btn btn-secondary" href="/history.html">View history</a>' +
      (result.scan_id ? '<button class="btn btn-danger-soft" id="delete-scan-btn" type="button">Delete this scan</button>' : "") +
      "</div></section>"
    );

    document.getElementById("analysis-root").innerHTML = parts.join("");
    drawCharts(product);
    wireDelete(result.scan_id);
  }

  function drawCharts(product) {
    if (typeof Chart === "undefined") return;
    const nutrition = product.nutrition || {};
    const macroKeys = [
      ["Protein", nutrition.protein_g],
      ["Carbohydrates", nutrition.carbohydrates_g],
      ["Fat", nutrition.fat_g],
    ].filter(function (pair) { return typeof pair[1] === "number"; });

    if (charts.macros) charts.macros.destroy();
    if (charts.key) charts.key.destroy();

    const macroCanvas = document.getElementById("macros-chart");
    if (macroCanvas) {
      if (macroEntriesPresent(macroKeys)) {
        charts.macros = new Chart(macroCanvas, {
          type: "doughnut",
          data: {
            labels: macroKeys.map(function (pair) { return pair[0]; }),
            datasets: [{
              data: macroKeys.map(function (pair) { return pair[1]; }),
              backgroundColor: ["#1b7f4b", "#a3d977", "#f0b429"],
              borderWidth: 0,
            }],
          },
          options: {
            responsive: true, maintainAspectRatio: false, cutout: "62%",
            plugins: { legend: { position: "bottom", labels: { boxWidth: 12, font: { size: 11 } } } },
          },
        });
      } else {
        macroCanvas.parentElement.innerHTML = '<div class="empty-state"><span class="emoji">🥗</span><p>Macronutrient data is not available for this product.</p></div>';
      }
    }

    const keyCanvas = document.getElementById("key-chart");
    if (keyCanvas) {
      const keyData = [
        ["Sugars", nutrition.sugars_g],
        ["Saturated fat", nutrition.saturated_fat_g],
        ["Fibre", nutrition.fiber_g],
        ["Protein", nutrition.protein_g],
      ];
      if (keyData.some(function (pair) { return typeof pair[1] === "number"; })) {
        charts.key = new Chart(keyCanvas, {
          type: "bar",
          data: {
            labels: keyData.map(function (pair) { return pair[0]; }),
            datasets: [{
              label: "g per 100",
              data: keyData.map(function (pair) { return typeof pair[1] === "number" ? pair[1] : 0; }),
              backgroundColor: ["#c0392b", "#e0a400", "#1b7f4b", "#24975a"],
              borderRadius: 6,
            }],
          },
          options: {
            responsive: true, maintainAspectRatio: false,
            plugins: { legend: { display: false } },
            scales: { y: { beginAtZero: true, grid: { color: "#eef4f0" }, ticks: { font: { size: 10 } } }, x: { grid: { display: false }, ticks: { font: { size: 10 } } } },
          },
        });
      } else {
        keyCanvas.parentElement.innerHTML = '<div class="empty-state"><span class="emoji">📊</span><p>Key nutrient values are missing.</p></div>';
      }
    }
  }

  function macroEntriesPresent(entries) {
    return entries.length > 0 && entries.some(function (pair) { return pair[1] > 0; });
  }

  function wireDelete(scanId) {
    const button = document.getElementById("delete-scan-btn");
    if (!button || !scanId) return;
    button.addEventListener("click", async function () {
      const confirmed = await UI.confirmDialog({
        title: "Delete this scan?",
        message: "This removes the analysis from your history. It cannot be undone.",
        confirmLabel: "Delete scan",
        danger: true,
      });
      if (!confirmed) return;
      UI.setBusy(button, true, "Deleting…");
      try {
        await UI.api("/api/history/" + encodeURIComponent(scanId), { method: "DELETE" });
        UI.forgetCachedScan(scanId);
        UI.toast("Scan deleted.");
        window.location.href = "/history.html";
      } catch (error) {
        UI.setBusy(button, false);
        UI.toast(error.message, "error");
      }
    });
  }

  /* ---------- Input wiring ---------- */
  const TAB_KEYS = ["search", "barcode", "manual"];

  function showTab(name, options) {
    const opts = options || {};
    TAB_KEYS.forEach(function (key) {
      const selected = key === name;
      const panel = document.getElementById("panel-" + key);
      if (panel) {
        panel.style.display = selected ? "block" : "none";
        panel.setAttribute("aria-hidden", selected ? "false" : "true");
      }
      const tab = document.getElementById("tab-" + key);
      if (tab) {
        tab.className = "btn btn-sm " + (selected ? "btn-primary" : "btn-secondary");
        tab.setAttribute("aria-selected", selected ? "true" : "false");
        tab.setAttribute("tabindex", selected ? "0" : "-1");
      }
    });
    if (opts.focus) {
      const active = document.getElementById("tab-" + name);
      if (active) active.focus();
    }
  }

  function wireTabs() {
    TAB_KEYS.forEach(function (key, index) {
      const tab = document.getElementById("tab-" + key);
      if (!tab) return;
      tab.addEventListener("click", function () { showTab(key); });
      tab.addEventListener("keydown", function (event) {
        let next = null;
        if (event.key === "ArrowRight" || event.key === "ArrowDown") {
          next = (index + 1) % TAB_KEYS.length;
        } else if (event.key === "ArrowLeft" || event.key === "ArrowUp") {
          next = (index - 1 + TAB_KEYS.length) % TAB_KEYS.length;
        } else if (event.key === "Home") {
          next = 0;
        } else if (event.key === "End") {
          next = TAB_KEYS.length - 1;
        }
        if (next === null) return;
        event.preventDefault();
        showTab(TAB_KEYS[next], { focus: true });
      });
    });
    showTab(window.location.hash === "#manual" ? "manual" : "search");
  }

  function wireInputs() {
    wireTabs();

    const scanBtn = document.getElementById("android-scan-btn");
    if (UI.androidScannerAvailable()) {
      scanBtn.style.display = "inline-flex";
      scanBtn.addEventListener("click", function () { UI.startBarcodeScan(); });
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
              search.value = code;
              showTab("search", { focus: true });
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

    document.getElementById("barcode-form").addEventListener("submit", function (event) {
      event.preventDefault();
      const value = document.getElementById("barcode-input").value.trim();
      if (!/^\d{8,14}$/.test(value)) {
        UI.toast("Enter a barcode with 8 to 14 digits.", "error");
        return;
      }
      history.replaceState(null, "", "/analysis.html?barcode=" + encodeURIComponent(value));
      document.getElementById("input-panel").style.display = "none";
      analyzeBarcode(value);
    });

    document.getElementById("search-btn").addEventListener("click", runSearch);
    document.getElementById("search-input").addEventListener("keydown", function (event) {
      if (event.key === "Enter") { event.preventDefault(); runSearch(); }
    });

    document.getElementById("manual-form").addEventListener("submit", function (event) {
      event.preventDefault();
      submitManual();
    });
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
        results.innerHTML = '<div class="alert alert-warning">No match found. You can <a href="#manual" id="manual-link">enter the label values manually</a>.</div>';
        const link = document.getElementById("manual-link");
        if (link) link.addEventListener("click", function (event) { event.preventDefault(); showTab("manual"); });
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
          document.getElementById("input-panel").style.display = "none";
          analyzeProduct(product);
        });
      });
    } catch (error) {
      results.innerHTML = '<div class="alert alert-danger">' + UI.escapeHtml(error.message) + "</div>";
    }
  }

  function readNumber(id) {
    const value = document.getElementById(id).value.trim();
    return value === "" ? undefined : Number(value);
  }

  function submitManual() {
    const name = document.getElementById("m-name").value.trim();
    if (!name) {
      UI.toast("Product name is required.", "error");
      return;
    }
    const nutrition = {
      energy_kcal: readNumber("n-energy"),
      fat_g: readNumber("n-fat"),
      saturated_fat_g: readNumber("n-satfat"),
      carbohydrates_g: readNumber("n-carbs"),
      sugars_g: readNumber("n-sugars"),
      protein_g: readNumber("n-protein"),
      fiber_g: readNumber("n-fiber"),
      sodium_mg: readNumber("n-sodium"),
    };
    Object.keys(nutrition).forEach(function (key) {
      if (nutrition[key] === undefined) delete nutrition[key];
    });
    if (!Object.keys(nutrition).length) {
      UI.toast("Enter at least one nutrition value.", "error");
      return;
    }
    const allergens = document.getElementById("m-allergens").value
      .split(",")
      .map(function (value) { return value.trim(); })
      .filter(Boolean);

    const payload = {
      product: {
        name: name,
        brand: document.getElementById("m-brand").value.trim() || null,
        barcode: document.getElementById("m-barcode").value.trim() || null,
        serving_size: document.getElementById("m-serving").value.trim() || null,
        ingredients_text: document.getElementById("m-ingredients").value.trim() || null,
        allergens: allergens,
        is_beverage: document.getElementById("m-beverage").checked,
        nutrition: nutrition,
      },
    };
    document.getElementById("input-panel").style.display = "none";
    analyzeProduct(payload.product);
  }

  (async function init() {
    try {
      const user = await UI.bootProtectedPage("analysis");
      if (!user) return;
      wireInputs();

      const params = new URLSearchParams(window.location.search);
      const scanId = params.get("scan");
      const barcode = params.get("barcode");
      const pending = params.get("pending");

      if (scanId) {
        await loadScan(scanId);
      } else if (barcode) {
        document.getElementById("input-panel").style.display = "none";
        await analyzeBarcode(barcode);
      } else if (pending) {
        const raw = sessionStorage.getItem("nutriscan_pending_product");
        sessionStorage.removeItem("nutriscan_pending_product");
        if (raw) {
          document.getElementById("input-panel").style.display = "none";
          await analyzeProduct(JSON.parse(raw));
        } else {
          status('<div class="alert alert-warning">The selected product expired. Please search again.</div>');
        }
      }
    } catch (error) {
      UI.toast(error.message || "Could not load the analysis page.", "error");
    }
  })();
})();

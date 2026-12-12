/* ==========================================================================
   NutriScan AI — motion & interaction layer
   Pointer spotlight, scroll reveal, score-ring animation, count-ups and
   button ripples. Pure progressive enhancement: if this file fails to load
   or the user prefers reduced motion, the UI stays fully usable.
   ========================================================================== */
(function () {
  "use strict";

  var reduceMotion = window.matchMedia
    ? window.matchMedia("(prefers-reduced-motion: reduce)")
    : { matches: false, addEventListener: function () {} };

  var supportsObserver = typeof window.IntersectionObserver === "function";
  var supportsMutation = typeof window.MutationObserver === "function";
  var root = document.documentElement;

  /* ---------- Scroll reveal ---------------------------------------------- */
  var revealObserver = null;

  function prepareReveal(node) {
    if (!supportsObserver || reduceMotion.matches) return;
    if (node.classList.contains("is-visible")) return;
    revealObserver.observe(node);
  }

  function prepareRevealGroup(container) {
    var nodes = container.querySelectorAll(".reveal:not(.is-visible)");
    Array.prototype.forEach.call(nodes, function (node, index) {
      if (!node.style.getPropertyValue("--reveal-delay")) {
        node.style.setProperty("--reveal-delay", Math.min(index, 6) * 70 + "ms");
      }
      prepareReveal(node);
    });
  }

  function initReveal() {
    if (!supportsObserver || reduceMotion.matches) return;
    revealObserver = new IntersectionObserver(
      function (entries) {
        entries.forEach(function (entry) {
          if (!entry.isIntersecting) return;
          entry.target.classList.add("is-visible");
          revealObserver.unobserve(entry.target);
        });
      },
      { rootMargin: "0px 0px -8% 0px", threshold: 0.12 }
    );
    root.classList.add("js-motion");
  }

  /* ---------- Pointer spotlight ----------------------------------------- */
  var SPOTLIGHT = ".card, .feature, .card-hero, .hero-preview, .compare-product, .auth-card";

  function trackSpotlight(event) {
    var target = event.target && event.target.closest ? event.target.closest(SPOTLIGHT) : null;
    if (!target) return;
    var rect = target.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    target.style.setProperty("--mx", ((event.clientX - rect.left) / rect.width) * 100 + "%");
    target.style.setProperty("--my", ((event.clientY - rect.top) / rect.height) * 100 + "%");
  }

  /* ---------- Button ripple --------------------------------------------- */
  function spawnRipple(event) {
    if (reduceMotion.matches) return;
    var button = event.target && event.target.closest ? event.target.closest(".btn") : null;
    if (!button || button.disabled) return;
    var rect = button.getBoundingClientRect();
    var size = Math.max(rect.width, rect.height) * 0.62;
    var ripple = document.createElement("span");
    ripple.className = "ripple";
    ripple.style.width = size + "px";
    ripple.style.height = size + "px";
    ripple.style.left = event.clientX - rect.left - size / 2 + "px";
    ripple.style.top = event.clientY - rect.top - size / 2 + "px";
    button.appendChild(ripple);
    window.setTimeout(function () {
      if (ripple.parentNode) ripple.parentNode.removeChild(ripple);
    }, 700);
  }

  /* ---------- Score rings ------------------------------------------------ */
  function animateRing(ring) {
    if (ring.getAttribute("data-ring-ready") === "true") return;
    ring.setAttribute("data-ring-ready", "true");
    var target = parseFloat(ring.style.getPropertyValue("--value"));
    if (isNaN(target)) return;
    if (reduceMotion.matches) return;
    ring.style.setProperty("--value", "0");
    // Force the registered custom property to settle at 0 before animating.
    void ring.offsetWidth;
    window.requestAnimationFrame(function () {
      window.requestAnimationFrame(function () {
        ring.style.setProperty("--value", String(target));
      });
    });
  }

  /* ---------- Count-ups --------------------------------------------------- */
  function animateCount(node) {
    if (node.getAttribute("data-count-ready") === "true") return;
    node.setAttribute("data-count-ready", "true");
    var target = parseFloat(node.getAttribute("data-count"));
    if (isNaN(target)) return;
    var decimals = parseInt(node.getAttribute("data-count-decimals") || "0", 10);
    var suffix = node.getAttribute("data-count-suffix") || "";
    var prefix = node.getAttribute("data-count-prefix") || "";
    if (reduceMotion.matches) {
      node.textContent = prefix + target.toFixed(decimals) + suffix;
      return;
    }
    var duration = 1100;
    var started = null;
    function step(timestamp) {
      if (started === null) started = timestamp;
      var progress = Math.min((timestamp - started) / duration, 1);
      var eased = 1 - Math.pow(1 - progress, 3);
      node.textContent = prefix + (target * eased).toFixed(decimals) + suffix;
      if (progress < 1) window.requestAnimationFrame(step);
    }
    node.textContent = prefix + (0).toFixed(decimals) + suffix;
    window.requestAnimationFrame(step);
  }

  /* ---------- Hydration ---------------------------------------------------- */
  function hydrate(container) {
    prepareRevealGroup(container);
    var rings = container.querySelectorAll(".score-ring");
    Array.prototype.forEach.call(rings, animateRing);
    var counters = container.querySelectorAll("[data-count]");
    Array.prototype.forEach.call(counters, animateCount);
  }

  /* ---------- Boot --------------------------------------------------------- */
  function boot() {
    initReveal();
    hydrate(document);

    if (!reduceMotion.matches) {
      document.addEventListener("pointermove", trackSpotlight, { passive: true });
      document.addEventListener("click", spawnRipple, true);
    }

    if (supportsMutation) {
      var pending = false;
      var observer = new MutationObserver(function (records) {
        if (pending) return;
        pending = true;
        window.requestAnimationFrame(function () {
          pending = false;
          records.forEach(function (record) {
            Array.prototype.forEach.call(record.addedNodes, function (node) {
              if (node.nodeType !== 1) return;
              hydrate(node);
            });
          });
        });
      });
      observer.observe(document.body, { childList: true, subtree: true });
    }

    // Failsafe: never leave reveal content hidden if the observer never fires.
    window.setTimeout(function () {
      var hidden = document.querySelectorAll(".reveal:not(.is-visible)");
      Array.prototype.forEach.call(hidden, function (node) {
        var rect = node.getBoundingClientRect();
        if (rect.top < window.innerHeight * 1.15) node.classList.add("is-visible");
      });
    }, 1400);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot, { once: true });
  } else {
    boot();
  }
})();

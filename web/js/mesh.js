/* ==========================================================================
   NutriScan AI — ambient mesh renderer
   Draws a soft, layered gradient mesh on a <canvas data-mesh> element.
   Progressive enhancement: respects prefers-reduced-motion (static frame),
   pauses when offscreen/hidden, and never blocks page interactivity.
   ========================================================================== */
(function () {
  "use strict";

  var reduceMotion = window.matchMedia
    ? window.matchMedia("(prefers-reduced-motion: reduce)")
    : { matches: false };

  var palettes = {
    hero: [
      { x: 0.18, y: 0.22, r: 0.55, color: [163, 217, 119], a: 0.55, dx: 0.018, dy: 0.014, p: 0.00017 },
      { x: 0.82, y: 0.18, r: 0.62, color: [76, 175, 125], a: 0.42, dx: -0.014, dy: 0.02, p: 0.00021 },
      { x: 0.72, y: 0.72, r: 0.58, color: [36, 151, 90], a: 0.36, dx: -0.02, dy: -0.012, p: 0.00015 },
      { x: 0.28, y: 0.78, r: 0.5, color: [15, 81, 50], a: 0.28, dx: 0.016, dy: -0.018, p: 0.00019 },
      { x: 0.52, y: 0.42, r: 0.46, color: [217, 255, 158], a: 0.32, dx: 0.012, dy: 0.016, p: 0.00023 }
    ],
    page: [
      { x: 0.12, y: 0.12, r: 0.5, color: [163, 217, 119], a: 0.22, dx: 0.012, dy: 0.01, p: 0.00014 },
      { x: 0.88, y: 0.2, r: 0.56, color: [76, 175, 125], a: 0.18, dx: -0.01, dy: 0.014, p: 0.00017 },
      { x: 0.78, y: 0.82, r: 0.52, color: [36, 151, 90], a: 0.16, dx: -0.014, dy: -0.01, p: 0.00013 },
      { x: 0.2, y: 0.86, r: 0.46, color: [15, 81, 50], a: 0.12, dx: 0.01, dy: -0.012, p: 0.00016 }
    ],
    auth: [
      { x: 0.2, y: 0.18, r: 0.58, color: [163, 217, 119], a: 0.48, dx: 0.016, dy: 0.012, p: 0.00016 },
      { x: 0.84, y: 0.24, r: 0.6, color: [76, 175, 125], a: 0.38, dx: -0.012, dy: 0.018, p: 0.0002 },
      { x: 0.74, y: 0.78, r: 0.56, color: [36, 151, 90], a: 0.32, dx: -0.018, dy: -0.01, p: 0.00014 },
      { x: 0.22, y: 0.82, r: 0.52, color: [20, 108, 67], a: 0.26, dx: 0.014, dy: -0.016, p: 0.00018 }
    ]
  };

  function rgba(c, a) {
    return "rgba(" + c[0] + "," + c[1] + "," + c[2] + "," + a + ")";
  }

  function initCanvas(canvas) {
    if (canvas.__meshReady) return;
    canvas.__meshReady = true;

    var ctx = canvas.getContext("2d", { alpha: true });
    if (!ctx) return;

    var kind = canvas.getAttribute("data-mesh") || "page";
    var blobs = (palettes[kind] || palettes.page).map(function (b) {
      return { x: b.x, y: b.y, r: b.r, color: b.color, a: b.a, dx: b.dx, dy: b.dy, p: b.p, t: Math.random() * Math.PI * 2 };
    });

    var width = 0;
    var height = 0;
    var dpr = 1;
    var raf = 0;
    var running = false;
    var visible = true;
    var last = 0;

    function resize() {
      var rect = canvas.getBoundingClientRect();
      if (!rect.width || !rect.height) return;
      dpr = Math.min(window.devicePixelRatio || 1, 2);
      width = Math.max(1, Math.floor(rect.width));
      height = Math.max(1, Math.floor(rect.height));
      canvas.width = Math.floor(width * dpr);
      canvas.height = Math.floor(height * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      draw(0);
    }

    function draw(time) {
      ctx.clearRect(0, 0, width, height);
      var base = kind === "hero" ? "#f4fbf6" : (kind === "auth" ? "#eef8f1" : "#f7fbf8");
      ctx.fillStyle = base;
      ctx.fillRect(0, 0, width, height);
      ctx.globalCompositeOperation = "screen";

      for (var i = 0; i < blobs.length; i++) {
        var b = blobs[i];
        var ox = Math.sin(time * b.p + b.t) * b.dx;
        var oy = Math.cos(time * b.p * 1.1 + b.t) * b.dy;
        var cx = (b.x + ox) * width;
        var cy = (b.y + oy) * height;
        var radius = b.r * Math.max(width, height);
        var grad = ctx.createRadialGradient(cx, cy, radius * 0.05, cx, cy, radius);
        grad.addColorStop(0, rgba(b.color, b.a));
        grad.addColorStop(0.45, rgba(b.color, b.a * 0.55));
        grad.addColorStop(1, rgba(b.color, 0));
        ctx.fillStyle = grad;
        ctx.beginPath();
        ctx.arc(cx, cy, radius, 0, Math.PI * 2);
        ctx.fill();
      }

      ctx.globalCompositeOperation = "source-over";
      // Soft vignette/highlight for depth.
      var vignette = ctx.createRadialGradient(width * 0.5, height * 0.35, width * 0.1, width * 0.5, height * 0.5, width * 0.85);
      vignette.addColorStop(0, "rgba(255,255,255,0.18)");
      vignette.addColorStop(1, "rgba(11,61,44,0.04)");
      ctx.fillStyle = vignette;
      ctx.fillRect(0, 0, width, height);
    }

    function frame(time) {
      if (!running) return;
      if (!last) last = time;
      draw(time);
      raf = window.requestAnimationFrame(frame);
    }

    function start() {
      if (running || reduceMotion.matches || !visible) {
        draw(performance.now ? performance.now() : Date.now());
        return;
      }
      running = true;
      raf = window.requestAnimationFrame(frame);
    }

    function stop() {
      running = false;
      if (raf) window.cancelAnimationFrame(raf);
      raf = 0;
    }

    if (typeof ResizeObserver === "function") {
      var ro = new ResizeObserver(function () { resize(); });
      ro.observe(canvas);
    } else {
      window.addEventListener("resize", resize);
    }

    if (typeof IntersectionObserver === "function") {
      var io = new IntersectionObserver(function (entries) {
        visible = entries[0] && entries[0].isIntersecting;
        if (visible) start(); else stop();
      }, { threshold: 0.01 });
      io.observe(canvas);
    }

    document.addEventListener("visibilitychange", function () {
      if (document.hidden) stop(); else start();
    });

    if (reduceMotion.addEventListener) {
      reduceMotion.addEventListener("change", function () {
        if (reduceMotion.matches) { stop(); draw(0); } else { start(); }
      });
    }

    resize();
    if (reduceMotion.matches) {
      draw(0);
    } else {
      start();
    }
  }

  function boot() {
    var canvases = document.querySelectorAll("canvas[data-mesh]");
    Array.prototype.forEach.call(canvases, initCanvas);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot, { once: true });
  } else {
    boot();
  }
})();

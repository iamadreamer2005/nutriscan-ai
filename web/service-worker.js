/* ==========================================================================
   NutriScan AI — service worker
   - Precaches the static app shell so pages load offline.
   - NEVER caches /api/* responses. Saved assessments are cached in
     localStorage by app.js, which lets the UI label them as stale/offline.
   - A new AI request is never attempted while offline because app.js rejects
     API calls when navigator.onLine is false.
   ========================================================================== */
"use strict";

const VERSION = "nutriscan-v7";
const LEGACY_VERSIONS = ["nutriscan-v1", "nutriscan-v2", "nutriscan-v3", "nutriscan-v4", "nutriscan-v5", "nutriscan-v6"];
const STATIC_CACHE = `${VERSION}-static`;
const PAGE_CACHE = `${VERSION}-pages`;
const RUNTIME_CACHE = `${VERSION}-runtime`;

const APP_SHELL = [
  "/",
  "/index.html",
  "/login.html",
  "/dashboard.html",
  "/analysis.html",
  "/history.html",
  "/profile.html",
  "/compare.html",
  "/offline.html",
  "/404.html",
  "/500.html",
  "/manifest.json",
  "/css/styles.css",
  "/js/app.js",
  "/js/motion.js",
  "/js/mesh.js",
  "/js/scanner.js",
  "/js/landing.js",
  "/js/login.js",
  "/js/dashboard.js",
  "/js/analysis.js",
  "/js/history.js",
  "/js/profile.js",
  "/js/compare.js",
  "/assets/icons/icon.svg",
  "/assets/icons/icon-192.png",
  "/assets/icons/icon-512.png",
  "/assets/icons/sprite.svg",
  "/assets/img/logo-mark.svg",
  "/assets/img/hero-render.svg",
];

const CDN_ASSETS = [
  "https://cdn.jsdelivr.net/npm/@zxing/browser@0.1.5/umd/zxing-browser.min.js",
  "https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js",
  "https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2",
  "https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=Sora:wght@600;700;800&display=swap",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    (async () => {
      const cache = await caches.open(STATIC_CACHE);
      // Cache local files strictly; one missing file should not abort install.
      await Promise.all(
        APP_SHELL.map((url) =>
          cache.add(url).catch(() => {
            /* optional file not available in this deployment */
          })
        )
      );
      const runtime = await caches.open(RUNTIME_CACHE);
      await Promise.all(
        CDN_ASSETS.map((url) =>
          runtime.add(new Request(url, { mode: "cors" })).catch(() => {
            /* CDN may be blocked; app still works without charts */
          })
        )
      );
      await self.skipWaiting();
    })()
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    (async () => {
      const keys = await caches.keys();
      await Promise.all(
        keys
          .filter(
            (key) =>
              LEGACY_VERSIONS.some((legacy) => key.startsWith(legacy)) ||
              (key.startsWith("nutriscan-") && !key.startsWith(VERSION))
          )
          .map((key) => caches.delete(key))
      );
      await self.clients.claim();
    })()
  );
});

function isApiRequest(url) {
  return url.pathname.startsWith("/api/");
}

async function networkFirstPage(request) {
  const cache = await caches.open(PAGE_CACHE);
  try {
    const response = await fetch(request);
    if (response && response.ok) {
      cache.put(request, response.clone());
    }
    return response;
  } catch (_) {
    // 1. The exact page that was cached at runtime.
    const cached = (await cache.match(request)) || (await caches.match(request));
    if (cached) return cached;

    // 2. The install-time precached copy for this specific page.
    const url = new URL(request.url);
    const path = url.pathname === "/" ? "/index.html" : url.pathname;
    const shell = await caches.match(path, { cacheName: STATIC_CACHE });
    if (shell) return shell;

    // 3. The dedicated offline page must win over the landing page.
    const offline = await caches.match("/offline.html");
    if (offline) return offline;

    // 4. Last resort: the landing page.
    const landing = await caches.match("/index.html");
    if (landing) return landing;
    return new Response("Offline", { status: 503, statusText: "Service Unavailable" });
  }
}

async function cacheFirstAsset(request) {
  const cached = await caches.match(request);
  // Stale-while-revalidate: serve fast from cache, refresh in the background so
  // a new deployment is picked up on the next visit.
  const network = fetch(request)
    .then((response) => {
      if (response && (response.ok || response.type === "opaque")) {
        caches.open(RUNTIME_CACHE).then((cache) => cache.put(request, response.clone()));
      }
      return response;
    })
    .catch(() => null);

  if (cached) return cached;
  const response = await network;
  return response || new Response("", { status: 504, statusText: "Offline" });
}

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.method !== "GET") return;

  const url = new URL(request.url);

  // API traffic is network-only: offline data comes from localStorage and is
  // explicitly labelled by the UI. Never serve a stale API response silently.
  if (isApiRequest(url)) return;

  if (request.mode === "navigate") {
    event.respondWith(networkFirstPage(request));
    return;
  }

  if (url.origin === self.location.origin) {
    event.respondWith(cacheFirstAsset(request));
    return;
  }

  // Only cache known static CDNs. Everything else cross-origin (notably
  // Supabase Auth, which can return account data) stays network-only.
  const CACHEABLE_CROSS_ORIGIN = [
    "https://cdn.jsdelivr.net",
    "https://fonts.googleapis.com",
    "https://fonts.gstatic.com",
  ];
  if (CACHEABLE_CROSS_ORIGIN.indexOf(url.origin) !== -1) {
    event.respondWith(cacheFirstAsset(request));
  }
});

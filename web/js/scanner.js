/* ==========================================================================
   NutriScan AI — browser camera scanner
   - Uses the native BarcodeDetector API when the browser supports it.
   - Falls back to ZXing (loaded from jsDelivr, already allowed by the CSP).
   - Reads 1D product barcodes and QR codes from the device camera.
   - Never sends camera frames anywhere: decoding happens in the browser.
   ========================================================================== */
(function () {
  "use strict";

  var ZXING_URL = "https://cdn.jsdelivr.net/npm/@zxing/browser@0.1.5/umd/zxing-browser.min.js";
  var FORMATS = ["ean_13", "ean_8", "upc_a", "upc_e", "code_128", "qr_code"];
  var active = null;

  function cameraError(error) {
    var name = error && error.name ? error.name : "";
    if (name === "NotAllowedError" || name === "PermissionDeniedError" ||
        name === "SecurityError") {
      return "Camera permission was denied. Allow camera access for this site in your browser, then try again.";
    }
    if (name === "NotFoundError" || name === "DevicesNotFoundError" ||
        name === "OverconstrainedError") {
      return "No usable camera was found on this device.";
    }
    if (name === "NotReadableError" || name === "TrackStartError") {
      return "The camera is in use by another app. Close it and try again.";
    }
    return "Could not start the camera: " +
      (error && error.message ? error.message : "unknown error");
  }

  function stopTracks(stream) {
    if (!stream || typeof stream.getTracks !== "function") return;
    stream.getTracks().forEach(function (track) {
      try { track.stop(); } catch (_) { /* already stopped */ }
    });
  }

  function loadZxing() {
    if (window.ZXingBrowser && window.ZXingBrowser.BrowserMultiFormatReader) {
      return Promise.resolve();
    }
    return new Promise(function (resolve, reject) {
      var script = document.createElement("script");
      script.src = ZXING_URL;
      script.async = true;
      script.onload = function () {
        if (window.ZXingBrowser && window.ZXingBrowser.BrowserMultiFormatReader) resolve();
        else reject(new Error("The scanner library could not be initialised."));
      };
      script.onerror = function () {
        reject(new Error("The scanner library could not be downloaded. Check your connection."));
      };
      document.head.appendChild(script);
    });
  }

  function buildOverlay() {
    var previousOverflow = document.body.style.overflow;
    var root = document.createElement("div");
    root.setAttribute("role", "dialog");
    root.setAttribute("aria-modal", "true");
    root.setAttribute("aria-label", "Scan a barcode or QR code");
    root.style.cssText = "position:fixed;inset:0;z-index:9999;background:rgba(4,18,12,.88);" +
      "display:flex;align-items:center;justify-content:center;padding:16px;";

    var box = document.createElement("div");
    box.style.cssText = "width:min(680px,96vw);max-height:94vh;overflow:auto;background:#fff;" +
      "border-radius:18px;padding:18px;box-shadow:0 24px 80px rgba(0,0,0,.45);";

    var title = document.createElement("h3");
    title.textContent = "Scan a barcode or QR code";
    title.style.cssText = "margin:0 0 6px;font-size:1.15rem;color:#0f5132;";

    var hint = document.createElement("p");
    hint.className = "muted";
    hint.textContent = "Point your camera at the code. Hold steady until it is detected.";
    hint.style.cssText = "margin:0 0 12px;font-size:.9rem;";

    var video = document.createElement("video");
    video.setAttribute("playsinline", "");
    video.setAttribute("muted", "");
    video.setAttribute("autoplay", "");
    video.style.cssText = "display:block;width:100%;max-height:58vh;object-fit:cover;" +
      "background:#07140e;border-radius:12px;";

    var status = document.createElement("p");
    status.className = "muted";
    status.textContent = "Starting camera…";
    status.style.cssText = "margin:10px 0 12px;font-size:.875rem;min-height:1.2em;";

    var close = document.createElement("button");
    close.type = "button";
    close.className = "btn btn-secondary";
    close.textContent = "Cancel";
    close.style.cssText = "min-width:110px;";

    var row = document.createElement("div");
    row.className = "spread";
    row.appendChild(status);
    row.appendChild(close);
    box.appendChild(title);
    box.appendChild(hint);
    box.appendChild(video);
    box.appendChild(row);
    root.appendChild(box);
    document.body.appendChild(root);
    document.body.style.overflow = "hidden";

    var state = { onCancel: null, onCleanup: null };

    function cleanup() {
      if (state.onCleanup) {
        try { state.onCleanup(); } catch (_) { /* ignore */ }
        state.onCleanup = null;
      }
      video.pause();
      video.srcObject = null;
      if (root.parentNode) root.parentNode.removeChild(root);
      document.body.style.overflow = previousOverflow;
    }

    close.addEventListener("click", function () {
      if (state.onCancel) state.onCancel();
    });
    root.addEventListener("click", function (event) {
      if (event.target === root && state.onCancel) state.onCancel();
    });

    return { video: video, status: status, cleanup: cleanup, state: state, root: root };
  }

  function startNative(ui, finish) {
    var detector;
    try {
      detector = new window.BarcodeDetector({ formats: FORMATS });
    } catch (_) {
      detector = null;
    }
    if (!detector) return false;

    var stream = null;
    var frame = 0;
    var last = 0;
    var stopped = false;

    ui.state.onCleanup = function () {
      stopped = true;
      if (frame) window.cancelAnimationFrame(frame);
      stopTracks(stream);
    };

    navigator.mediaDevices.getUserMedia({
      audio: false,
      video: { facingMode: { ideal: "environment" } }
    }).then(function (media) {
      if (stopped) { stopTracks(media); return; }
      stream = media;
      ui.video.srcObject = media;
      ui.status.textContent = "Camera ready — show the code to the camera.";
      return ui.video.play();
    }).then(function () {
      if (!stopped) frame = window.requestAnimationFrame(scanFrame);
    }).catch(function (error) {
      finish(null, new Error(cameraError(error)));
    });

    function scanFrame(timestamp) {
      if (stopped) return;
      var ready = ui.video.readyState >= 2 && ui.video.videoWidth > 0;
      if (ready && (!timestamp || timestamp - last >= 180)) {
        last = timestamp || 0;
        detector.detect(ui.video).then(function (codes) {
          if (stopped) return;
          if (codes && codes.length) {
            var raw = codes[0].rawValue || codes[0].rawResult || "";
            if (raw.trim()) { finish(raw.trim(), null); return; }
          }
          frame = window.requestAnimationFrame(scanFrame);
        }).catch(function () {
          if (!stopped) frame = window.requestAnimationFrame(scanFrame);
        });
        return;
      }
      frame = window.requestAnimationFrame(scanFrame);
    }
    return true;
  }

  function startZxing(ui, finish) {
    var reader = new window.ZXingBrowser.BrowserMultiFormatReader();
    var controls = null;
    var stopped = false;
    var started = false;

    ui.state.onCleanup = function () {
      stopped = true;
      try {
        if (controls && typeof controls.stop === "function") controls.stop();
        else {
          reader.stopContinuousDecode();
          reader.stopStreams();
        }
      } catch (_) { /* ignore */ }
    };

    reader.decodeFromConstraints({
      audio: false,
      video: { facingMode: { ideal: "environment" } }
    }, ui.video, function (result) {
      if (stopped) return;
      if (result && result.getText && result.getText().trim()) {
        finish(result.getText().trim(), null);
      }
    }).then(function (newControls) {
      if (stopped) { newControls.stop(); return; }
      controls = newControls;
      started = true;
      ui.status.textContent = "Camera ready — show the code to the camera.";
    }).catch(function (error) {
      if (stopped) return;
      finish(null, new Error(cameraError(error)));
    });

    // Give the user feedback while the camera is starting.
    if (!started) ui.status.textContent = "Starting camera…";
  }

  function start(options) {
    options = options || {};
    if (active) return Promise.reject(new Error("The scanner is already open."));
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      return Promise.reject(new Error(
        "Camera scanning needs a modern browser on HTTPS (or localhost). " +
        "You can still type the barcode manually."
      ));
    }

    var ui = buildOverlay();
    active = ui;
    var settled = false;

    return new Promise(function (resolve, reject) {
      function finish(value, error) {
        if (settled) return;
        settled = true;
        ui.cleanup();
        active = null;
        if (error) {
          if (!error.cancelled) error.cancelled = false;
          reject(error);
        } else {
          resolve(value);
        }
      }
      ui.state.onCancel = function () {
        var error = new Error("Scan cancelled.");
        error.cancelled = true;
        finish(null, error);
      };

      var usedNative = false;
      try {
        usedNative = startNative(ui, finish);
      } catch (_) {
        usedNative = false;
      }
      if (usedNative) return;

      loadZxing().then(function () {
        if (!settled) startZxing(ui, finish);
      }).catch(function (error) {
        finish(null, error);
      });
    });
  }

  window.NutriScanScanner = {
    start: start,
    isBusy: function () { return !!active; }
  };
})();

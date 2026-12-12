package com.nutriscan.ai;

import android.annotation.SuppressLint;
import android.content.Intent;
import android.graphics.Bitmap;
import android.net.Uri;
import android.os.Bundle;
import android.view.View;
import android.webkit.JavascriptInterface;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.ProgressBar;
import android.widget.Toast;

import androidx.activity.OnBackPressedCallback;
import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.contract.ActivityResultContracts;
import androidx.appcompat.app.AppCompatActivity;

import org.json.JSONObject;

import java.util.Locale;

/**
 * Hosts the NutriScan AI web frontend in a WebView and exposes a small,
 * explicitly whitelisted JavaScript bridge for native barcode scanning.
 *
 * Only the app's own origin is loaded internally; any other http(s) link opens
 * in the device browser. Google/Supabase OAuth is deliberately NOT completed
 * inside the WebView (it is unreliable there): the attempt is surfaced to the
 * user and handed to the system browser. See the docs for the full limitation.
 */
public class MainActivity extends AppCompatActivity {

    public static final String EXTRA_BARCODE = "extra_barcode";
    public static final String EXTRA_SCAN_ERROR = "extra_scan_error";

    /** Hook for a future native OAuth return; no intent-filter is registered yet. */
    private static final String CUSTOM_RETURN_SCHEME = "nutriscan";

    private WebView webView;
    private ProgressBar progressBar;
    private boolean showingOfflinePage = false;

    // Parsed once from the build-time URL so origin checks compare exact values.
    private String appScheme = "";
    private String appHost = "";
    private int appPort = -1;

    private final ActivityResultLauncher<Intent> scannerLauncher =
            registerForActivityResult(new ActivityResultContracts.StartActivityForResult(), result -> {
                Intent data = result.getData();
                if (data != null) {
                    String error = data.getStringExtra(EXTRA_SCAN_ERROR);
                    if (error != null && !error.isEmpty()) {
                        notifyScanError(error);
                        return;
                    }
                }
                if (result.getResultCode() != RESULT_OK || data == null) {
                    notifyScanCancelled();
                    return;
                }
                String barcode = data.getStringExtra(EXTRA_BARCODE);
                if (barcode != null && !barcode.isEmpty()) {
                    deliverBarcodeToWebApp(barcode);
                }
            });

    @SuppressLint("SetJavaScriptEnabled")
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_main);

        Uri configured = Uri.parse(BuildConfig.WEB_APP_URL);
        if (configured.getScheme() != null) {
            appScheme = configured.getScheme().toLowerCase(Locale.US);
        }
        if (configured.getHost() != null) {
            appHost = configured.getHost().toLowerCase(Locale.US);
        }
        appPort = configured.getPort();

        webView = findViewById(R.id.webView);
        progressBar = findViewById(R.id.progressBar);

        WebSettings settings = webView.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setDatabaseEnabled(true);
        settings.setLoadWithOverviewMode(true);
        settings.setUseWideViewPort(true);
        settings.setSupportZoom(false);
        settings.setBuiltInZoomControls(false);
        settings.setMediaPlaybackRequiresUserGesture(true);
        settings.setCacheMode(WebSettings.LOAD_DEFAULT);
        // The web app never needs file:// access, so keep it off.
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        settings.setUserAgentString(settings.getUserAgentString() + " NutriScanAndroid/1.0");

        webView.addJavascriptInterface(new ScannerBridge(), "NutriScanAndroid");
        webView.setWebChromeClient(new WebChromeClient() {
            @Override
            public void onProgressChanged(WebView view, int newProgress) {
                progressBar.setProgress(newProgress);
                progressBar.setVisibility(newProgress >= 100 ? View.GONE : View.VISIBLE);
            }
        });

        webView.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                Uri uri = request.getUrl();
                // Defensive hook for a future custom-scheme OAuth return.
                if (CUSTOM_RETURN_SCHEME.equalsIgnoreCase(uri.getScheme())) {
                    reloadConfiguredApp();
                    return true;
                }
                // Google OAuth cannot be completed inside a WebView. Do not
                // pretend it works: explain it and hand the flow to the browser.
                if (isOAuthAuthorizeUrl(uri)) {
                    Toast.makeText(MainActivity.this, R.string.oauth_webview_unsupported,
                            Toast.LENGTH_LONG).show();
                    openInExternalBrowser(uri);
                    return true;
                }
                if (isAppOrigin(uri)) {
                    return false;
                }
                openInExternalBrowser(uri);
                return true;
            }

            @Override
            public void onPageStarted(WebView view, String url, Bitmap favicon) {
                Uri started = Uri.parse(url);
                if (!"file".equalsIgnoreCase(started.getScheme())) {
                    showingOfflinePage = false;
                }
            }

            @Override
            public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                // Only replace the whole page for main-frame failures.
                if (request.isForMainFrame() && !showingOfflinePage) {
                    showingOfflinePage = true;
                    view.loadUrl("file:///android_asset/offline.html");
                }
            }
        });

        getOnBackPressedDispatcher().addCallback(this, new OnBackPressedCallback(true) {
            @Override
            public void handleOnBackPressed() {
                if (webView.canGoBack()) {
                    webView.goBack();
                } else {
                    setEnabled(false);
                    getOnBackPressedDispatcher().onBackPressed();
                }
            }
        });

        if (savedInstanceState != null) {
            webView.restoreState(savedInstanceState);
        } else {
            webView.loadUrl(BuildConfig.WEB_APP_URL);
        }
    }

    /**
     * Real origin validation. Compares the parsed scheme/host/port exactly; it
     * never uses startsWith, so a host such as 10.0.2.2:5000.evil.com is rejected.
     */
    private boolean isAppOrigin(Uri uri) {
        String scheme = uri.getScheme();
        if (scheme == null) {
            return false;
        }
        scheme = scheme.toLowerCase(Locale.US);
        if (!"http".equals(scheme) && !"https".equals(scheme)) {
            return false;
        }

        // Validate the raw authority strictly instead of trusting getHost().
        // Android's getHost() can return "10.0.2.2" for the malformed authority
        // "10.0.2.2:5000.evil.com" (with getPort() = -1), so we require the
        // authority to be exactly "host" or "host:<digits>" with no userinfo.
        String authority = uri.getAuthority();
        if (authority == null || authority.isEmpty() || authority.indexOf('@') >= 0) {
            return false;
        }
        String hostPart = authority;
        int port = -1;
        int colon = authority.lastIndexOf(':');
        if (colon >= 0) {
            hostPart = authority.substring(0, colon);
            String portText = authority.substring(colon + 1);
            if (portText.isEmpty() || portText.length() > 5) {
                return false;
            }
            for (int i = 0; i < portText.length(); i++) {
                if (!Character.isDigit(portText.charAt(i))) {
                    return false; // e.g. "5000.evil.com"
                }
            }
            port = Integer.parseInt(portText);
        }

        hostPart = hostPart.toLowerCase(Locale.US);
        String resolvedHost = uri.getHost();
        if (resolvedHost == null || !hostPart.equals(resolvedHost.toLowerCase(Locale.US))) {
            return false;
        }
        String host = hostPart;

        boolean local = isLocalHost(host);
        if (!local && host.equals(appHost) && "https".equals(appScheme)
                && !"https".equals(scheme)) {
            return false; // never downgrade the deployed app to cleartext
        }

        if (host.equals(appHost) || local) {
            if (local) {
                // Emulator / adb-reverse hosts: port 5000 when present.
                return port == -1 || port == 5000 || port == appPort;
            }
            // Deployed host: only default web ports (or the configured one).
            return port == -1 || port == 80 || port == 443 || port == appPort;
        }
        return false;
    }

    private static boolean isLocalHost(String host) {
        return "10.0.2.2".equals(host) || "127.0.0.1".equals(host) || "localhost".equals(host);
    }

    /** True for Supabase-hosted OAuth authorize/callback navigations. */
    private static boolean isOAuthAuthorizeUrl(Uri uri) {
        String host = uri.getHost();
        String path = uri.getPath();
        if (host == null || path == null) {
            return false;
        }
        String lowerHost = host.toLowerCase(Locale.US);
        String lowerPath = path.toLowerCase(Locale.US);
        return lowerHost.endsWith(".supabase.co")
                && lowerPath.startsWith("/auth/v1/")
                && (lowerPath.contains("authorize") || lowerPath.contains("callback"));
    }

    private void openInExternalBrowser(Uri uri) {
        try {
            startActivity(new Intent(Intent.ACTION_VIEW, uri));
        } catch (Exception ignored) {
            Toast.makeText(this, R.string.no_browser, Toast.LENGTH_SHORT).show();
        }
    }

    private void reloadConfiguredApp() {
        showingOfflinePage = false;
        webView.loadUrl(BuildConfig.WEB_APP_URL);
    }

    /**
     * Sends a scanned value to the web page using the callback the frontend
     * defines (window.onBarcodeScanned), falling back to a toast. The value is
     * JSON-escaped so quotes, backslashes and control characters cannot break
     * out of the JavaScript string literal.
     */
    private void deliverBarcodeToWebApp(String barcode) {
        String safe = JSONObject.quote(barcode);
        String js = "(function(){ if (typeof window.onBarcodeScanned === 'function') {"
                + " window.onBarcodeScanned(" + safe + "); return true; } return false; })();";
        webView.evaluateJavascript(js, value -> {
            if (value == null || "false".equals(value)) {
                Toast.makeText(this, getString(R.string.barcode_scanned, barcode),
                        Toast.LENGTH_LONG).show();
            }
        });
    }

    /** Notifies the page when the user backs out of the scanner. */
    private void notifyScanCancelled() {
        webView.evaluateJavascript(
                "(function(){ if (typeof window.onBarcodeScanCancelled === 'function') {"
                        + " window.onBarcodeScanCancelled(); return true; } return false; })();",
                null);
    }

    /**
     * Native -> web error path. Called when ML Kit fails to analyse a frame;
     * the web page receives window.onBarcodeScanError(message) with a toast
     * fallback for offline/cached pages that do not define the callback.
     */
    private void notifyScanError(String message) {
        String text = (message == null || message.isEmpty()) ? "Barcode scan failed." : message;
        String safe = JSONObject.quote(text);
        String js = "(function(){ if (typeof window.onBarcodeScanError === 'function') {"
                + " window.onBarcodeScanError(" + safe + "); return true; } return false; })();";
        webView.evaluateJavascript(js, value -> {
            if (value == null || "false".equals(value)) {
                Toast.makeText(this, getString(R.string.barcode_scan_error, text),
                        Toast.LENGTH_LONG).show();
            }
        });
    }

    @Override
    protected void onSaveInstanceState(Bundle outState) {
        super.onSaveInstanceState(outState);
        webView.saveState(outState);
    }

    @Override
    protected void onDestroy() {
        if (webView != null) {
            webView.removeJavascriptInterface("NutriScanAndroid");
            webView.destroy();
        }
        super.onDestroy();
    }

    /** Exposed to JavaScript as window.NutriScanAndroid (see web/js/app.js). */
    private class ScannerBridge {

        @JavascriptInterface
        public boolean isNativeApp() {
            return true;
        }

        @JavascriptInterface
        public String getAppVersion() {
            return BuildConfig.VERSION_NAME;
        }

        @JavascriptInterface
        public String getPlatform() {
            return "android";
        }

        @JavascriptInterface
        public void scanBarcode() {
            runOnUiThread(() -> scannerLauncher.launch(
                    new Intent(MainActivity.this, BarcodeScannerActivity.class)));
        }

        /** Kept as an alias so older cached builds keep working. */
        @JavascriptInterface
        public void startBarcodeScan() {
            scanBarcode();
        }

        @JavascriptInterface
        public void showToast(String message) {
            if (message == null) {
                return;
            }
            runOnUiThread(() -> Toast.makeText(MainActivity.this, message, Toast.LENGTH_SHORT).show());
        }

        @JavascriptInterface
        public void reloadApp() {
            runOnUiThread(MainActivity.this::reloadConfiguredApp);
        }
    }
}

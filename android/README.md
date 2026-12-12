# NutriScan AI — Android Application

The Android app is a thin, secure shell around the deployed NutriScan AI web
frontend, plus a native camera barcode scanner. It does not duplicate the UI:
the same Flask-served pages run inside a WebView, so a web fix immediately
benefits the app.

## What is implemented

| Piece | Implementation |
| --- | --- |
| Web container | `MainActivity` + `WebView` (JavaScript, DOM storage, no file access) |
| Barcode scanning | `BarcodeScannerActivity` — CameraX `PreviewView` + `ImageAnalysis`, Google ML Kit `barcode-scanning` (bundled model, works offline) |
| Formats | EAN-13, EAN-8, UPC-A, UPC-E, CODE-128 (format filtered on both ML Kit and app side) |
| Scanner UI | `ScanOverlayView` draws the dimmed frame and green targeting window; torch toggle; close button |
| Camera permission | Runtime request with a clear denial message; `uses-feature required=false` so non-camera devices can install |
| JS bridge | `window.NutriScanAndroid` (see below) |
| Offline | Web app banner/cache plus a local `assets/offline.html` retry page on main-frame network failure |
| Security | Exact-origin validation (parsed scheme/host/port, never prefix matching); cleartext disabled except `10.0.2.2`/`localhost` for debug; external links open in the browser; no `file://` access; JS bridge exposes only non-sensitive methods; scanned barcodes are JSON-escaped before injection |

Package: `com.nutriscan.ai` (debug builds use `com.nutriscan.ai.debug`).
Min SDK 24, target/compile SDK 35. Java 17.

## Project files

```
android/
├── settings.gradle
├── build.gradle                    Android Gradle Plugin 8.7.3
├── gradle.properties
├── gradlew, gradlew.bat            Gradle wrapper scripts
├── gradle/wrapper/gradle-wrapper.jar
├── gradle/wrapper/gradle-wrapper.properties
└── app/
    ├── build.gradle                SDK levels, signing, WEB_APP_URL
    ├── proguard-rules.pro
    └── src/main/
        ├── AndroidManifest.xml
        ├── assets/offline.html
        ├── java/com/nutriscan/ai/
        │   ├── MainActivity.java
        │   ├── BarcodeScannerActivity.java
        │   └── ScanOverlayView.java
        └── res/
            ├── drawable/ic_launcher_app.xml
            ├── layout/activity_main.xml, activity_barcode.xml
            ├── values/strings.xml, colors.xml, themes.xml
            └── xml/network_security_config.xml, data_extraction_rules.xml
```

## JavaScript bridge contract

The web app detects the native shell and calls the scanner:

```js
// web/js/app.js
if (window.NutriScanAndroid && typeof window.NutriScanAndroid.scanBarcode === "function") {
  window.NutriScanAndroid.scanBarcode();
} else {
  // browser: show a "type the barcode" fallback
}
```

Native side (`MainActivity.ScannerBridge`, exposed as `NutriScanAndroid`):

| Method | Purpose |
| --- | --- |
| `scanBarcode()` | Launches the camera scanner |
| `startBarcodeScan()` | Alias kept for older cached pages |
| `isNativeApp()` | `true`, lets the page show the native scan button |
| `getPlatform()` | `"android"` |
| `getAppVersion()` | `BuildConfig.VERSION_NAME` |
| `showToast(message)` | Short native toast |
| `reloadApp()` | Reloads the configured web URL (used by the offline page) |

After a successful scan the activity returns the value, and `MainActivity`
calls the page callback:

```js
window.onBarcodeScanned("8901030895210");
```

Cancelling the scanner calls `window.onBarcodeScanCancelled()`. An ML Kit
analysis failure is reported through a native path that calls
`window.onBarcodeScanError(message)`; if the page does not define it, a toast is
shown instead.

Only these strings cross the bridge; no token, profile or health data is passed
to native code, and the scanner never talks to a network API directly.

### Origin validation and OAuth

In-app navigation is allowed only for the configured app origin. The shell
parses each URL and compares scheme, host and port exactly — `10.0.2.2`,
`127.0.0.1`, `localhost` (port 5000 when present) and the configured host — so a
look-alike host such as `http://10.0.2.2:5000.evil.com` is rejected and opened
externally.

Google OAuth is **not** completed inside the WebView. When a Supabase OAuth
navigation is detected the app shows a message and hands it to the system
browser. Use demo mode or an email magic link inside the app. See
[`docs/setup.md`](../docs/setup.md) for details.

## Backend URL configuration

`WEB_APP_URL` is a `buildConfigField` in `app/build.gradle`:

* debug default: `http://10.0.2.2:5000` (the emulator's alias for the host PC)
* release default: `https://nutriscan-ai.onrender.com` — change this to your
  real Render URL before building a release
* either can be overridden per build:

```bash
./gradlew assembleDebug   -Pnutriscan.webAppUrl=http://192.168.1.20:5000
./gradlew assembleRelease -Pnutriscan.releaseUrl=https://your-service.onrender.com
```

Physical device on the same Wi-Fi: run Flask with `HOST=0.0.0.0`, allow Python
through Windows Firewall, and use the PC's LAN IP. Cleartext HTTP is only
allowed for `10.0.2.2`, `127.0.0.1` and `localhost` in
`res/xml/network_security_config.xml`; a LAN IP over HTTP will be blocked by
design. For a phone demo, either use `adb reverse tcp:5000 tcp:5000` and
`http://127.0.0.1:5000`, or deploy to Render over HTTPS.

## Build and install

### Android Studio

1. **File → Open** → select the `android` folder.
2. Let Gradle sync (AGP 8.7.3, Gradle 8.9, JDK 17 or 21). Install SDK Platform 35 if
   prompted.
3. Pick an emulator or device and press **Run**.

### Command line (Windows)

```powershell
cd android
.\gradlew.bat assembleDebug
adb install -r app\build\outputs\apk\debug\app-debug.apk
```

> The Gradle wrapper is included. The debug APK was built successfully with
> JDK 21 + SDK Platform 35 (`gradlew.bat :app:assembleDebug`). If Android
> Studio's bundled JBR is newer than Gradle 8.9 supports, set `JAVA_HOME` to a
> JDK 17/21 install before running Gradle (otherwise you may see
> `Unsupported class file major version 69`).

### Verified run

The debug APK (`com.nutriscan.ai.debug`, ~26 MB) was installed and launched on
the `Medium_Phone_API_37.0` emulator against the local backend:

```powershell
adb install -r app\build\outputs\apk\debug\app-debug.apk
adb shell am start -n com.nutriscan.ai.debug/com.nutriscan.ai.MainActivity
```

With the backend on `http://localhost:5000`, the WebView loaded the landing
page, assets, sprite and `/api/config` through `http://10.0.2.2:5000`. See
[`docs/screenshots/android-app.png`](../docs/screenshots/android-app.png).

> If a freshly booted emulator reports "Network is unreachable", connect its
> virtual Wi-Fi once: `adb shell cmd wifi connect-network AndroidWifi open`.
> On a physical phone use `adb reverse tcp:5000 tcp:5000` and build with
> `-Pnutriscan.webAppUrl=http://127.0.0.1:5000`.

### Release APK

```powershell
keytool -genkeypair -v -keystore nutriscan-release.jks -keyalg RSA -keysize 2048 -validity 10000 -alias nutriscan
```

Create `android\keystore.properties` (git-ignored):

```properties
storeFile=../nutriscan-release.jks
storePassword=YOUR_STORE_PASSWORD
keyAlias=nutriscan
keyPassword=YOUR_KEY_PASSWORD
```

Then:

```powershell
.\gradlew.bat assembleRelease -Pnutriscan.releaseUrl=https://your-service.onrender.com
```

Output: `app\build\outputs\apk\release\app-release.apk`.
Without `keystore.properties` the release build is signed with the debug key:
installable for a demo, not publishable.

## Permissions

```xml
<uses-permission android:name="android.permission.INTERNET" />
<uses-permission android:name="android.permission.ACCESS_NETWORK_STATE" />
<uses-permission android:name="android.permission.CAMERA" />
<uses-feature android:name="android.hardware.camera" android:required="false" />
```

Camera permission is requested only when the scanner opens. Denial shows a
message and returns to the app; the rest of the app keeps working.

## Behaviour notes

* Back button navigates WebView history before exiting.
* Progress bar reflects page load progress.
* `allowBackup="false"` and restrictive `data_extraction_rules.xml`: no session
  or cached data is included in cloud backups or device-to-device transfer.
* Mixed content is never allowed.
* ML Kit's bundled model means barcode detection does not need Google Play
  Services or a network connection; product lookup still needs the backend.

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| Offline page at launch | Backend not running or wrong `WEB_APP_URL`; emulator must use `10.0.2.2`, not `localhost` |
| Scanner is black | Emulator camera not configured; use a physical device or an emulator with a virtual camera |
| "Camera unavailable" | Another app holds the camera, or the device has none |
| Cleartext blocked | Use HTTPS, or `adb reverse` + `127.0.0.1` for local demos |
| Google sign-in leaves the app | Expected: OAuth is handled in the system browser, not the WebView. Use demo mode or an email magic link in the app, and sign in with Google on desktop/browser |
| Gradle sync fails on JDK | Set **Gradle JDK** to 17 in Android Studio settings |

## Limitations

* There is no native offline data store on the Android side; offline viewing
  relies on the WebView's `localStorage` cache from previous sessions.
* Barcode scanning is tested manually; no instrumentation tests are included.
* Google OAuth is not supported inside the embedded WebView — it is handed to
  the system browser. Use demo mode or an email magic link in the app; the
  browser/desktop app supports Google sign-in normally. A native custom-scheme
  OAuth return is possible future work, not a supported path today.

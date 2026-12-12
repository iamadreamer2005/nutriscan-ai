@echo off
REM =========================================================================
REM NutriScan AI - first-run launcher (Windows)
REM
REM Usage:
REM   first_run.bat            -> set up + run the web/backend app
REM   first_run.bat android    -> build the Android debug APK, then run the app
REM   first_run.bat tests      -> run the pytest suite instead of starting
REM
REM Exit codes:
REM   0 = success
REM   1 = setup/build/test failure
REM The backend runs in a separate "NutriScan Backend" window. Close that window
REM (or press Ctrl+C there) to stop it. API keys go in backend\.env.
REM =========================================================================
setlocal enabledelayedexpansion
cd /d "%~dp0"

set "ROOT=%~dp0"
set "BACKEND=%ROOT%backend"
set "VENV=%BACKEND%\.venv"
set "PYTHON=%VENV%\Scripts\python.exe"

echo.
echo === NutriScan AI ===
echo Root: %ROOT%

REM --- 1. Python -----------------------------------------------------------
where python >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python not found on PATH.
    echo         Install Python 3.11+ from https://www.python.org/downloads/
    echo         and tick "Add python.exe to PATH", then re-run this file.
    pause
    exit /b 1
)

REM --- 2. Virtual environment ---------------------------------------------
if not exist "%PYTHON%" (
    echo [1/4] Creating virtual environment...
    python -m venv "%VENV%"
    if errorlevel 1 (
        echo [ERROR] Failed to create virtual environment.
        pause
        exit /b 1
    )
) else (
    echo [1/4] Virtual environment found.
)

REM --- 3. Dependencies -----------------------------------------------------
echo [2/4] Installing Python dependencies...
"%PYTHON%" -m pip install --upgrade pip >nul 2>&1
"%PYTHON%" -m pip install -r "%BACKEND%\requirements-dev.txt"
if errorlevel 1 (
    echo [ERROR] Dependency installation failed.
    pause
    exit /b 1
)

REM --- 4. Environment file -------------------------------------------------
if not exist "%BACKEND%\.env" (
    if not exist "%BACKEND%\.env.example" (
        echo [ERROR] backend\.env.example is missing. Cannot create the local config.
        pause
        exit /b 1
    )
    copy "%BACKEND%\.env.example" "%BACKEND%\.env" >nul
    if errorlevel 1 (
        echo [ERROR] Could not create backend\.env.
        pause
        exit /b 1
    )
    echo [3/4] Created backend\.env with demo mode enabled.
    echo        Put your API keys in backend\.env (see CONFIGURE_API_KEYS.md).
) else (
    echo [3/4] backend\.env found.
)

REM --- 5. Tests mode -------------------------------------------------------
if /I "%~1"=="tests" (
    echo [4/4] Running pytest...
    cd /d "%BACKEND%"
    "%PYTHON%" -m pytest -q
    set "TEST_RC=!ERRORLEVEL!"
    echo.
    if "!TEST_RC!"=="0" (
        echo [OK] All tests passed.
    ) else (
        echo [ERROR] Tests failed with exit code !TEST_RC!.
    )
    pause
    exit /b !TEST_RC!
)

REM --- 6. Android build (optional) ----------------------------------------
if /I "%~1"=="android" (
    echo [4/4] Building Android debug APK...
    if not defined JAVA_HOME (
        echo [ERROR] JAVA_HOME is not set. Install JDK 17 or 21 and set JAVA_HOME.
        pause
        exit /b 1
    )
    "%JAVA_HOME%\bin\java.exe" -version 2>&1 | findstr /R /C:"version \"17" /C:"version \"21" >nul
    if errorlevel 1 (
        echo [ERROR] Android builds require JDK 17 or 21. JAVA_HOME points to:
        echo         %JAVA_HOME%
        pause
        exit /b 1
    )
    if not exist "%ROOT%android\gradlew.bat" (
        echo [ERROR] android\gradlew.bat not found.
        pause
        exit /b 1
    )
    pushd "%ROOT%android"
    call gradlew.bat :app:assembleDebug
    set "BUILD_RC=!ERRORLEVEL!"
    popd
    if not "!BUILD_RC!"=="0" (
        echo [ERROR] Android build failed with exit code !BUILD_RC!.
        pause
        exit /b 1
    )
    echo [OK] APK: android\app\build\outputs\apk\debug\app-debug.apk
)

:start_backend
REM --- 7. Start backend ----------------------------------------------------
REM Read PORT from backend\.env so the health check and browser use the same URL.
set "PORT=5000"
for /f "usebackq tokens=1,* delims==" %%A in (`findstr /B /C:"PORT=" "%BACKEND%\.env"`) do set "PORT=%%B"
set "APP_URL=http://localhost:!PORT!"

echo.
echo [4/4] Starting backend on !APP_URL! ...
cd /d "%BACKEND%"
start "NutriScan Backend" "%PYTHON%" run.py

REM Wait for /api/health instead of assuming a fixed startup time.
set /a HEALTH_TRIES=0
:wait_health
timeout /t 1 /nobreak >nul
curl -fsS "!APP_URL!/api/health" >nul 2>&1
if not errorlevel 1 goto health_ready
set /a HEALTH_TRIES+=1
if !HEALTH_TRIES! GEQ 30 goto health_failed
goto wait_health

:health_ready
echo [OK] Backend is healthy at !APP_URL!
start "" "!APP_URL!"
echo.
echo Backend is running in the "NutriScan Backend" window.
echo Demo login works without any API keys. Configure keys in backend\.env.
echo Close the backend window (or press Ctrl+C there) to stop.
echo.
pause
exit /b 0

:health_failed
echo.
echo [ERROR] Backend did not become healthy within 30 seconds.
echo         Check the "NutriScan Backend" window for the error.
echo         Common causes: PORT in backend\.env conflicts with another app,
echo         or Python dependencies failed to install.
pause
exit /b 1

@echo off
rem Builds the JARVIS Android app (APK).
rem   build_android.bat https://jarvis.example.com      - server address baked into the app (can be changed in the app)
rem   build_android.bat http://192.168.1.20:8000 debug  - debug build for testing on your home Wi-Fi (allows plain HTTP)
rem
rem Release signing (Play Store / stable updates): create a keystore once and keep it safe:
rem   keytool -genkeypair -v -keystore %%USERPROFILE%%\jarvis-release.jks -alias jarvis -keyalg RSA -keysize 2048 -validity 10000
rem then create mobile\flutter_app\android\key.properties with:
rem   storeFile=C:/Users/YOU/jarvis-release.jks
rem   storePassword=...
rem   keyAlias=jarvis
rem   keyPassword=...
rem Without key.properties the release APK is signed with the debug key (fine for your own phone).
setlocal
cd /d "%~dp0mobile\flutter_app"
where flutter >nul 2>&1 || (echo Flutter is not installed. See docs\INSTALL.md & exit /b 1)
set "SERVER=%~1"
if "%SERVER%"=="" (
  echo Usage: build_android.bat SERVER_URL [debug]
  exit /b 1
)
set "MODE=release"
if /I "%~2"=="debug" set "MODE=debug"
if "%MODE%"=="release" if /I "%SERVER:~0,5%"=="http:" (
  echo Release builds only talk to HTTPS servers. Use an https:// address, or add "debug" for home-network testing.
  exit /b 1
)
call flutter pub get || exit /b 1
rem one APK per processor type keeps each one small (the Hey JARVIS engine is large)
call flutter build apk --%MODE% --split-per-abi --dart-define=JARVIS_SERVER=%SERVER% || exit /b 1
echo.
echo APK for almost every phone: mobile\flutter_app\build\app\outputs\flutter-apk\app-arm64-v8a-%MODE%.apk
echo Very old 32-bit phones: app-armeabi-v7a-%MODE%.apk
echo Copy it to your phone and open it (allow "Install unknown apps" for your file manager when asked).

# BatterySense AI — Phase 6 Packaging, Security & Deployment

## Desktop Architecture Selection

BatterySense AI uses **PyWebView (Windows Edge WebView2) + PyInstaller** rather than Electron:

- Reuses Windows 10/11's built-in WebView2 runtime instead of bundling an extra Chromium browser (~150 MB+).
- Bundles the existing React production build (`frontend/dist`) and Python backend (`batterysense.api.server` + ML/SHAP/SQLite) into a single standalone desktop package.
- Zero manual terminal commands, Python, or Node.js installation required for end users.

## Security & Privacy Controls

- **Localhost only:** The embedded API binds exclusively to `127.0.0.1` on an OS-assigned free port (`port=0`), preventing port conflicts.
- **Per-launch session token:** Desktop mode generates a random `secrets.token_urlsafe(24)` token; all `/api/*` endpoints (except `/api/health`) require a matching `X-BatterySense-Token` header or `token` query parameter, blocking unauthorized local browser tabs.
- **Single-instance lock:** Windows named mutex (`Local\BatterySenseAI_Desktop_Singleton`) prevents duplicate desktop instances and duplicate monitoring workers.
- **User data isolation:** SQLite telemetry, UI settings, alert history, generated PDFs, and trained ML artifacts remain strictly under `%LOCALAPPDATA%\BatterySense\`, preserved across app upgrades and uninstalls.
- **Read-only system interaction:** Never automatically terminates processes, disables startup entries, or alters Windows settings.
- **SmartScreen notice:** Because the academic build is unsigned (no paid EV code-signing certificate), Windows Defender SmartScreen may display *"Windows protected your PC"* on first launch. Click **More info → Run anyway** when installing from a trusted local build.

## Building the Windows Executable & Installer

### 1. Build the React frontend

```powershell
npm --prefix frontend run build
```

### 2. Build `BatterySenseAI.exe` (PyInstaller)

```powershell
.\.venv\Scripts\pyinstaller.exe packaging\batterysense.spec --noconfirm
```

Output: `dist\BatterySenseAI\BatterySenseAI.exe` (onedir bundle for faster startup and cleaner antivirus/installer handling).

### 3. Build `BatterySenseAI-Setup.exe` (Inno Setup 6)

Install [Inno Setup 6](https://jrsoftware.org/isinfo.php), then run:

```powershell
"C:\Program Files (x86)\Inno Setup 6\ISCC.exe" packaging\installer.iss
```

Output: `dist\installer\BatterySenseAI-Setup.exe`

- Per-user install (`PrivilegesRequired=lowest` — no administrator rights required).
- Creates Start Menu entry and optional desktop shortcut.
- Preserves existing `%LOCALAPPDATA%\BatterySense\` history, settings, reports, and personalized ML models on upgrades.
- Clean uninstall via Windows Settings → Apps → Installed apps.

## Final Verification Checklist

- Run `python -m pytest -v` (automated backend + ML + API bridge + token auth tests).
- Run `npm --prefix frontend run build` (TypeScript + lazy-loaded Vite production bundle).
- Collect real unplugged discharge sessions outside the sandbox via `batterysense --interval 30` or the packaged app's background monitoring toggle to train personalized runtime/anomaly models.
- Test installation/uninstallation on a clean Windows 10/11 machine without Python/Node.js installed.

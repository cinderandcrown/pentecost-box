# Windows installer (scaffolding)

**Status: scaffold. Not built, not tested, not signed.** The app code is still changing, so no installer binary has been built.

What it will do:

1. Bundle **embedded Python 3.12** (python.org "embeddable package"), the app, and **offline wheels** (built with `pip download` from `requirements/value-windows.txt`), so the install needs no internet for Python packages.
2. Run a **first-run setup** (`firstrun.ps1`): if the Pentecost Box install drive is present, use its offline bundle; otherwise download models and Bibles, verify checksums, install, and run the self test.
3. Create Start-menu and desktop shortcuts that open the console.
4. Offer **auto-start**: a Scheduled Task at sign-in (default) or a Windows service (optional).
5. Add a firewall rule for the web port only, on the **Private** profile and **local subnet**.

## Files

| File | What |
|---|---|
| `build.ps1` | stages embedded Python, wheels and the app into `stage/`, then runs Inno Setup's `ISCC` |
| `pentecost-box.iss` | the Inno Setup script (wizard, shortcuts, tasks, uninstall) |
| `firstrun.ps1` | first-run model and Bible downloader with a progress display and checksum verification |

## Build (when the app is final)

```powershell
# needs Inno Setup 6 (ISCC.exe on PATH). Run on Windows.
.\packaging\windows\build.ps1 -PythonVersion 3.12.8
# output: packaging\windows\out\PentecostBoxSetup.exe (unsigned)
```

## Open decisions

1. **Service or Scheduled Task?** A Windows *service* runs in session 0, which usually cannot reach audio devices. So the default is a Scheduled Task at sign-in. Needs testing.
2. **Wrapper for the service**, if kept: WinSW (MIT) or NSSM (public domain). Not chosen.
3. **Piper licensing** (GPL on PyPI 1.3+). See [../../docs/INSTALLER_PLAN.md](../../docs/INSTALLER_PLAN.md). The wheel list must exclude or pin it before building.
4. **Code-signing certificate**: a purchase. Needs Nicholas's approval.
5. Pin the Python version and its SHA-256 (the script has a TODO).

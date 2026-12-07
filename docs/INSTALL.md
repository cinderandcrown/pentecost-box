# Install Pentecost Box

**Goal: download, double-click, done.** This page says what works today and what is planned.

> **Honest status (v0.1.0, pre-release).** The one-file installers below are **planned and scaffolded, not built or signed yet**.
> What works today is the *install drive* path (offline bundle, Windows or Linux) and the developer path.
> Plan and status: [INSTALLER_PLAN.md](INSTALLER_PLAN.md). Nothing here has been tested on a real Mac yet.

## Pick your computer

| You have | Use |
|---|---|
| A Windows 10/11 PC with an NVIDIA RTX card | [Windows](#windows) |
| A Mac with Apple Silicon (M1 or newer), for example a Mac mini | [Mac](#mac-apple-silicon) |
| A Jetson Orin Nano, an ASUS GX10 / DGX Spark, or an Ubuntu PC with an RTX card | [Field box (Linux)](#field-box-linux) |
| Just want to look at the pages | [Try it, no models](#try-it-no-models) |

## Windows

### Planned: download, double-click, done

1. Download `PentecostBoxSetup.exe` from the project's Releases page (**not published yet**).
2. Double-click it. Windows asks "Do you want to allow this app to make changes?" Click **Yes**.
   Until we buy a code-signing certificate, Windows SmartScreen may say "Windows protected your PC". Click **More info**, then **Run anyway**.
3. Click **Install**. The first time, it downloads the speech and translation files (about 30 GB free disk is needed) and checks each one.
   If you have the Pentecost Box install drive, plug it in and it uses that instead, with no internet.
4. When it finishes, the **Pentecost Box** icon is on your desktop. Double-click it. The console opens in your browser.
5. Follow [QUICK_START.md](QUICK_START.md).

Choices in the installer: a desktop and Start-menu shortcut, and "Start Pentecost Box when I sign in" (recommended).

### Works today: the install drive

1. Plug in the Pentecost Box drive.
2. Double-click **Install Pentecost Box (Windows).cmd** and click Yes once.
3. Enter the drive's passphrase if it is sealed.
4. It checks the PC, picks the right profile, verifies every file, installs, runs a self test and opens the console.

## Mac (Apple Silicon)

**Status: planned and untested.** There is no Mac release yet and no Mac performance has been measured.
The design is in [../packaging/macos/README.md](../packaging/macos/README.md).

### Planned: menu-bar app, drag to Applications

The Mac app is being built by another agent (Fire Fox): a small menu-bar app that starts and stops Pentecost Box and opens the console.
This is the plan, not a release.

1. Download `PentecostBox.dmg` from Releases (**not published yet**).
2. Open it and drag **Pentecost Box** into **Applications**.
3. Open it from Applications. An icon appears in the menu bar at the top of the screen.
4. The first time, it downloads the speech and translation files once into your Library folder and checks each one. Keep the Mac plugged in and online until it says it is ready.
5. macOS may ask: **"Do you want the application Pentecost Box to accept incoming network connections?"** Click **Allow**.
   In plain words: this lets the phones on your Wi-Fi reach the box. It does not open the box to the internet.
6. Choose **Open Console** in the menu, then follow [QUICK_START.md](QUICK_START.md).
7. Optional: choose **Start when I sign in**.

The release will be signed with an Apple Developer ID and notarized by Apple, so macOS should not show a scary warning.
That certificate is not created yet.

Notes for Macs:

- A Mac mini does not make its own Wi-Fi network without internet. In the field, plug the Mac into a small travel router (see [FIELD_SETUP.md](FIELD_SETUP.md)).
- Apple's built-in "Internet Sharing" needs an internet connection to share, so it is not the offline path.
- Memory matters more than the chip. See [HARDWARE.md](HARDWARE.md).

## Field box (Linux)

1. Plug in the install drive (or copy the folder to the box).
2. Run `sudo bash install/install.sh`. It finds the bundle, picks the profile, installs, starts the service and runs a self test.
3. Planned: a one-line installer and a flashable image. See [../packaging/field/README.md](../packaging/field/README.md).

## Try it, no models

```bash
git clone https://github.com/cinderandcrown/pentecost-box.git && cd pentecost-box
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
pbox --profile cpu-smoke serve --port 8080
```

Open http://127.0.0.1:8080/console. The test profile uses stand-ins, so it does not translate.

## Uninstall

- Windows: Settings > Apps > Pentecost Box > Uninstall.
- Mac: drag the app to the Bin, then delete `~/Library/Application Support/PentecostBox` if you want the data gone.
- Linux: `sudo systemctl disable --now pentecost-box`, then remove `/opt/pentecost-box` and `/var/lib/pentecost-box`.
- In the console, **Privacy > Quick wipe** destroys saved sessions first.

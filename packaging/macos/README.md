# Pentecost Box for Mac: packaging

This folder turns the Pentecost Box server into a **signed, notarized Mac app** for Apple Silicon (M1 and newer) Mac minis.
The app lives in the menu bar, starts the server, and keeps it running.

> **Status: written, not built.** This was written on a Linux computer with no Mac, no Xcode and no Apple certificate.
> Nothing here has been compiled, signed, notarized or run on a Mac, and no Codemagic or GitHub Actions build has been started.
> The shell scripts and the GitHub workflow pass their lint checks, the Python package list was tested on Linux, and the
> Python download was checksum-verified. Everything else needs a first real run on a Mac (or a Codemagic build). See
> "What is tested and what is not" and "How this was produced" at the end.
>
> **Primary cloud build: Codemagic** (free personal-plan M2 minutes). GitHub Actions is an optional, still-disabled
> fallback (disabled; see "The cloud build (GitHub Actions)").

## What you get

A drag-to-Applications disk image, `PentecostBox-0.1.0-arm64.dmg`, containing `Pentecost Box.app` (named `PentecostBox.app` on disk):

- A small **menu-bar app** (SwiftUI `MenuBarExtra`, macOS 14 or newer, Apple Silicon only, no Dock icon). The Dock and About-panel icon is the Fire from Heaven flame; the menu bar uses a one-color template of the same motif.
- A private copy of **Python 3.12** inside the app, with the server's packages installed. Nothing to install on the Mac.
- The menu shows the server status, the **phone address** (for example `http://192.168.1.20:8080/`), and buttons to open the
  console or listener page in the browser, copy the address, start/stop/restart, open the log folder and the models folder.
- Quitting the app stops the server.

## How it fits together

~~~
PentecostBox.app
├─ Contents/MacOS/PentecostBox          the Swift menu-bar app (supervisor)
├─ Contents/Resources/python/           bundled Python 3.12 + packages + the pentecost_box server
│    └─ bin/python3.12                  the interpreter the app launches as a CHILD PROCESS
├─ Contents/Resources/{LICENSE,NOTICE,THIRD_PARTY_LICENSES.md,TRADEMARKS.md}
└─ Contents/Info.plist                  microphone + local network text, "menu-bar only"

~/Library/Application Support/PentecostBox/   data folder (PBOX_DATA_DIR): models/, bin/, tls/, databases, site.toml
~/Library/Logs/PentecostBox/server.log        server output (rotates at 5 MB)
~~~

**Why a child process and not a background service (launchd):** macOS asks for microphone permission in the name of the app that
started the audio. If a launchd job ran the server, there would be no app name and no prompt, and macOS would silently give it
silence. Started by the app, the server shares the app's identity, so you get one normal "Pentecost Box would like to access the
microphone" prompt.

**Why models are not inside the app:** they are many gigabytes, and a signed app should not change. They live in
`~/Library/Application Support/PentecostBox/models` and survive app updates. The server already reads its models from
`<data folder>/models`, so the app just sets `PBOX_DATA_DIR` to that folder.

**What the app does to the server** (all in `Sources/ServerSupervisor.swift`):
starts `python3.12 -m pentecost_box serve` with `PBOX_DATA_DIR` and `PBOX_PORT` set; checks `/healthz` every 2 seconds for the
status light; restarts it if it dies (waits 1, 2, 4... up to 30 seconds, and stops trying after 5 starts in a minute so a broken
setup shows as "Problem" rather than looping forever); writes its output to the log; on quit sends it a polite stop and
forces it after a few seconds; and if the app itself ever crashed, the next launch stops the leftover server first.

**Ports:** web 8080 (change with the `PBOX_PORT` environment variable), HTTPS 8443 (the phone-microphone "Pulpit" page).
The server has **no Bonjour/mDNS advertising**, so `NSBonjourServices` is intentionally not in `Info.plist`.

## Files

| Path | What it is |
|---|---|
| `PentecostBox/project.yml` | XcodeGen spec (the project file is generated, never hand-edited) |
| `PentecostBox/Info.plist` | microphone and local-network text, `LSUIElement` = menu-bar only, app icon name |
| `PentecostBox/PentecostBox.entitlements` | the app: microphone only |
| `PentecostBox/PythonRuntime.entitlements` | only the embedded `python3.12`: microphone, library validation off, unsigned memory (see below) |
| `PentecostBox/Sources/*.swift` | the app: UI, server supervisor, first-run model download, address finder, paths, brand colors |
| `PentecostBox/Assets.xcassets` | Fire from Heaven app icon, menu-bar template glyph, brand color sets |
| `PentecostBox/AppIcon.icns` | fallback icon for bundles assembled without the asset-catalog compile step |
| `branding/` | source art, icon build script, preview sheet, and notes |
| `requirements-macos.txt` | Python packages for the Mac build (`piper-tts` and the CUDA packages are left out on purpose) |
| `site.toml.example` | example settings for a real Mac setup (not installed automatically) |
| `scripts/versions.env` | pinned Python version and sha256 |
| `scripts/fetch-python.sh` | download Python, verify sha256, install packages |
| `scripts/build-swift.sh` | XcodeGen, then `xcodebuild` (unsigned) |
| `scripts/assemble-app.sh` | put Python and the license files inside the app |
| `scripts/sign-app.sh` | sign every piece inside-out, then the app |
| `scripts/notarize.sh` | send to Apple and wait; prints Apple's log on failure |
| `scripts/staple-verify.sh` | attach the ticket, then check Gatekeeper |
| `scripts/make-dmg.sh` | make and sign the disk image |
| `scripts/smoke-test.sh` | run the bundled Python and the server; use before and after signing |
| `scripts/build-all.sh` | all of the above in order |
| `scripts/codemagic-build.sh` | Codemagic wrapper: import the certificate, write the API key, run `build-all.sh`, delete the temp files |
| `../../codemagic.yaml` | **primary** cloud build (Codemagic, manual only, free-plan M2). Never run. |
| `../../.github/workflows-disabled/macos-build.yml` | optional GitHub Actions fallback. **Disabled** (it lives in workflows-disabled, so GitHub does not run it). |

## Before anything can be signed: checklist for the Apple Developer Account Holder

Do these in order. The first two can only be done by the **Account Holder** of the Apple Developer account.

- [ ] **1. Check the account name.** Sign in at developer.apple.com, open *Membership details*, and confirm the Team ID
      shows your **organization's legal name**, not an individual. (The name on the certificate comes from here, so fix this first.)
- [ ] **2. Create the Developer ID Application certificate.** *Certificates, IDs & Profiles > Certificates > +*, choose
      **Developer ID Application**. Only the Account Holder can create it. It needs a certificate signing request made on a Mac
      (Keychain Access > Certificate Assistant > Request a Certificate from a Certificate Authority > save to disk).
- [ ] **3. Export it as a .p12.** On that Mac, in Keychain Access, find "Developer ID Application: Your Organization (YOUR_TEAM_ID)",
      expand it so the private key is included, right-click > *Export* > `.p12` with a strong password. Keep that file private.
- [ ] **4. Add the signing secrets to Codemagic** (primary cloud path; see the Codemagic section below). In the app's
      *Environment variables* tab, create a group named `pentecost_signing`, mark each variable **Secret**, and add:
      `DEVELOPER_ID_P12` (the .p12 as base64 text: `base64 -i cert.p12 | pbcopy`), `DEVELOPER_ID_P12_PASSWORD`, `ASC_KEY_P8`
      (paste the whole `.p8` file text), `ASC_KEY_ID`, `ASC_ISSUER_ID`, `APPLE_TEAM_ID` (your 10-character Team ID).
      GitHub Actions secrets are only needed if the optional GitHub fallback is ever turned on.
- [ ] **5. Use an App Store Connect API key with Developer or Admin access** for notarizing. Notarization does not need the key's app permissions, only a team key at that level.
- [ ] **6. Pick where the cloud build runs.** Codemagic's free personal plan is the primary path (see the Codemagic section).
      The GitHub Actions workflow stays disabled. Now that the repository is public, standard GitHub-hosted runners are generally
      free for public repositories, but check GitHub's current billing page before enabling it. Building on a Mac mini costs nothing.
- [ ] **7. Confirm the app's bundle ID.** The scripts use `com.cinderandcrown.pentecostbox` (an assumption, not registered
      anywhere; Developer ID apps do not need it registered). Change it in `project.yml` and `scripts/versions.env` if wanted.

## Build on a Mac (for the Mac mini)

You need: an Apple Silicon Mac, **Xcode** (full app from the App Store or developer.apple.com, not only Command Line Tools),
**XcodeGen** (`brew install xcodegen`), and the Developer ID certificate installed in your login keychain
(double-click the `.p12` and enter its password). Internet is needed for the build, not to run the finished app.

~~~bash
cd pentecost-box-oss/packaging/macos        # or wherever the repo is

# 1. Find your signing identity (the name in quotes, or just the 40-character hash):
security find-identity -v -p codesigning | grep "Developer ID Application"
export SIGN_IDENTITY="Developer ID Application: Your Organization (YOUR_TEAM_ID)"

# 2. Notarization key (put the file somewhere private; never commit it):
export ASC_KEY_PATH="$HOME/private/AuthKey_XXXXXXXXXX.p8"     # chmod 600 it
export ASC_KEY_ID="XXXXXXXXXX"
export ASC_ISSUER_ID="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"

# 3a. First try WITHOUT sending anything to Apple:
scripts/build-all.sh --skip-notarize

# 3b. The full run (sign, notarize app, staple, make dmg, notarize dmg, staple, verify):
scripts/build-all.sh
# result: packaging/macos/build/dist/PentecostBox-0.1.0-arm64.dmg
~~~

Or one step at a time (this is exactly what `build-all.sh` runs):

| # | Command | What happens |
|---|---|---|
| 1 | `scripts/fetch-python.sh` | downloads the pinned Python (checks sha256), installs packages from `requirements-macos.txt` (wheels only), builds and installs the server |
| 2 | `scripts/build-swift.sh` | `xcodegen generate`, then `xcodebuild` Release for arm64 with signing off |
| 3 | `scripts/assemble-app.sh` | copies Python and license files into the app; deletes things a notarized app does not need; compiles `.pyc` files now so the signed app never changes |
| 4 | `scripts/sign-app.sh` | signs each `.so` / `.dylib` / executable one by one (deepest first) with `--options runtime --timestamp`, then the app. **No `--deep`.** |
| 5 | `scripts/smoke-test.sh build/stage/PentecostBox.app` | runs the signed Python and the server; this catches "works unsigned, breaks signed" |
| 6 | `scripts/notarize.sh build/stage/PentecostBox.app` then `scripts/staple-verify.sh` on it | Apple scans it; the ticket is attached so the app opens with **no internet** |
| 7 | `scripts/make-dmg.sh` | puts the stapled app in a disk image and signs the image |
| 8 | `scripts/notarize.sh` and `scripts/staple-verify.sh` on the `.dmg` | same for the disk image; `spctl -a -vv` should say "accepted, source=Notarized Developer ID" |

The app is notarized on its own **and** inside the disk image on purpose: the church boxes may never be online, and a stapled
ticket is what lets Gatekeeper accept the app offline.

To test only the packaging logic on any computer (no signing): `PBOX_DRY_RUN=1 scripts/sign-app.sh <app>` lists exactly what
would be signed, in order. `scripts/fetch-python.sh --verify-only` checks the Python download on any computer.

### Which entitlements, and why

Hardened runtime is turned on by the signing step (`--options runtime`). There is **no App Sandbox** in v1 (the app starts a
Python server, listens on network ports and reads models from a folder in your home directory).

- **App (`PentecostBox.entitlements`):** only `com.apple.security.device.audio-input`. The Swift app loads no outside code.
- **Embedded `python3.12` (`PythonRuntime.entitlements`):**
  - `device.audio-input`: entitlements are **not** passed from the app to a child process, and the Python process is the one that
    opens the microphone, so it needs its own copy.
  - `cs.disable-library-validation`: a safety net in case any Python package ships a library signed by someone else. Since the
    build re-signs everything with our own certificate it may be unnecessary. Try removing it.
  - `cs.allow-unsigned-executable-memory`: **may** be needed by machine-learning libraries and by `cffi`/`ctypes`. It is a weaker
    setting. **Try the build without it first** (the instructions are in the file) and keep it only if the server then crashes.
- All other Python libraries are signed with **no** entitlements.

## The cloud build: Codemagic (primary)

File: `codemagic.yaml` at the repository root. This is the **primary** way to build, sign and notarize the Mac app in the
cloud. It uses the same scripts as a local Mac build (`scripts/codemagic-build.sh` wraps `scripts/build-all.sh`).

It is **manual only**. There is no `triggering:` section in the file, so Codemagic will not start a build on a push or a
pull request. Their docs say: "If no events are defined, you can start builds only manually."
([Starting builds automatically](https://docs.codemagic.io/yaml-running-builds/starting-builds-automatically/))

This workflow has never been run. The first build needs the Developer ID certificate and the secrets below.

### Free-plan limits (checked 7 Dec 2026)

From [Codemagic's pricing page](https://docs.codemagic.io/billing/pricing/):

- The free plan is for a **personal** (individual) account. You cannot invite collaborators on that plan.
- Individuals get **500 free minutes per month** on **macOS M2** machines. They reset on the 1st of each month.
- **Free minutes are not available if you are using a Team.** Add the app to a personal Codemagic account, not a Team.
- The only Mac type on the free plan is `mac_mini_m2` (Apple silicon M2 Mac mini). `mac_mini_m4` and the others need billing
  enabled. ([Using codemagic.yaml](https://docs.codemagic.io/yaml-basic-configuration/yaml-getting-started/))
- The pricing page lists the M2 machine as 8-core CPU / 8 GB RAM. Minutes past the free 500, if billing were turned on,
  are $0.095 per minute. Leave billing off and stay inside the 500 free minutes.
- A first build (download Python, compile, notarize twice) may take a few tens of minutes. The workflow's time limit is
  90 minutes (Codemagic allows 1 to 120). Tick *skip_notarize* on a first test to save minutes.

### Connect the GitHub repo

([Adding apps](https://docs.codemagic.io/getting-started/adding-apps/))

1. Sign in to Codemagic on a **personal** account (not a Team, so the 500 free minutes still apply).
2. Click **Add application** and choose **GitHub**. If asked, click **Authorize Codemagic CI/CD**, then **Install GitHub App**,
   install it on the account or organization that owns the repository, and choose **Select repositories only** with just this repo.
3. Select the repository and finish adding the application. Codemagic picks up `codemagic.yaml` from the repository root.

### Create the environment group and secrets

([Environment variables and variable groups](https://docs.codemagic.io/yaml-basic-configuration/configuring-environment-variables/))

1. Open the app in Codemagic and go to the **Environment variables** tab.
2. For each name below, enter the name, paste the value, type `pentecost_signing` as the group (the first one creates the
   group), tick **Secret**, and click Add. Secret values are hidden in the UI and in the logs.
   - `DEVELOPER_ID_P12`: the `.p12` as base64 text (`base64 -i cert.p12 | pbcopy` on a Mac)
   - `DEVELOPER_ID_P12_PASSWORD`: the password chosen when exporting the `.p12`
   - `ASC_KEY_P8`: the full text of the App Store Connect API key file (the `.p8` itself, not base64)
   - `ASC_KEY_ID`: that key's ID
   - `ASC_ISSUER_ID`: the issuer ID from the App Store Connect keys page
   - `APPLE_TEAM_ID`: your 10-character Apple Team ID
3. The workflow file already lists `pentecost_signing` under `environment.groups`, so the build machine receives them.

We do **not** use Codemagic's App Store Connect integration for notarizing. Their
[macOS signing docs](https://docs.codemagic.io/yaml-code-signing/signing-macos/) show `notarytool` with an Apple ID and
an app-specific password only. Apple's `notarytool` also accepts an API key (`--key` / `--key-id` / `--issuer`), which is
what `scripts/notarize.sh` already uses. The wrapper writes `ASC_KEY_P8` to a mode-600 temp file and deletes it when the
build ends.

### Start a build and download the .dmg

1. In Codemagic, open the app and click **Start new build**.
2. Choose the branch that has `codemagic.yaml` and the workflow **Pentecost Box macOS (signed, notarized .dmg)**.
3. Leave *skip_notarize* off for a real signed, notarized disk image. Turn it on only for a cheaper first test
   (signs the app but does not send it to Apple).
4. Press the button to start. Watch the log. On success, open the **Artifacts** section on the build page and download
   the `.dmg`. If you do not see the `.dmg` on its own, download the artifacts zip: Codemagic only lists some file types
   (ipa, app, pkg, zip, and a few others) as separate items, and the `.dmg` may be inside that zip.
   ([Using codemagic.yaml: Artifacts](https://docs.codemagic.io/yaml-basic-configuration/yaml-getting-started/))
5. Then follow "Test on the Mac mini" below, using a fresh download, not a file copied from the build machine.

What the workflow runs, in order: install XcodeGen; import the Developer ID certificate into a temporary keychain
(`keychain initialize`, `keychain add-certificates`); write the API key to a temp file; then `fetch-python`,
`build-swift`, `assemble-app`, sign inside-out, `smoke-test`, notarize and staple the app, make the `.dmg`, notarize and
staple the `.dmg`, and `spctl` verify. There is no publishing step: no GitHub release, no email, no Slack, no App Store.

Xcode is pinned to **26.6**. It is available on Codemagic ([Xcode 26.6 specs](https://docs.codemagic.io/specs-macos/xcode-26-6/));
the default there (since 29 Nov 2026) is 27.2 and 27.3 is "edge". Change the `xcode:` line in `codemagic.yaml` to bump it.

## The cloud build (GitHub Actions): optional fallback, DISABLED

File: `.github/workflows-disabled/macos-build.yml`. Codemagic is the primary path; this is only a backup. It lives in
`workflows-disabled`, so GitHub never runs it, and its job also has `if: false`. It does the same steps on a GitHub macOS
machine (`macos-26`, Xcode 26.6). The header in that file talks about paid minutes on a private repository; the repository is
public now, and standard GitHub-hosted runners are generally free for public repositories (check GitHub's billing page).

- **To use it:** copy it to `.github/workflows/`, delete the `if: false` line, add the same six secret names as GitHub Actions
  secrets, and run it by hand from the Actions tab (`workflow_dispatch` only). Tick *skip_notarize* for a cheaper first test.
- **What it does:** makes a temporary keychain, imports `DEVELOPER_ID_P12`, finds the "Developer ID Application" identity for
  `APPLE_TEAM_ID`, writes `ASC_KEY_P8` to a mode-600 temp file, runs `build-all.sh`, uploads the `.dmg` as a **workflow artifact**
  (not a release, 14-day retention), then **always** deletes the keychain and the key file.
- Secrets are referenced by name only. Have a person review its secret handling before any first run.

## Models

The app does **not** bundle models. They are downloaded once, on first use, into
`~/Library/Application Support/PentecostBox/models` (and `bin/` for the helper programs), then checked with SHA-256.

**The Mac model stack (profile `mac-apple-silicon`, now in `pentecost_box/profiles/`, untested on a real Mac):**

| Job | Program | License | Default model |
|---|---|---|---|
| Speech to text | whisper.cpp `whisper-server` with Metal | MIT | Whisper large-v3-turbo q5_0 (MIT) |
| Translation | llama.cpp `llama-server` with Metal (`-ngl 99`) | MIT | TranslateGemma 4B Q4_K_M (Gemma Terms of Use) |
| Helper (sermon packs, Forge) | llama.cpp `llama-server` | MIT | Qwen3 1.7B Q8_0 (Apache-2.0) |
| Voices | none by default (captions only) | n/a | Piper is optional and **not bundled**, see ../../docs/PIPER_LICENSING.md |

The server starts the two helper programs itself (`servers.manage = true`), bound to 127.0.0.1 only.

**First run:** `scripts/first-run-models.sh` does everything in order: `fetch-runtimes.sh` (pinned llama.cpp release with its SHA-256,
and whisper.cpp built from a pinned tag), then `pbox --profile mac-apple-silicon bundle build / verify / install`, then writes
`site.toml` with `profile = "mac-apple-silicon"`. The menu-bar app runs it for you: **Download Models (first run)...** runs the bundled copy (`Contents/Resources/scripts/`) with the
app's own Python (`PBOX_PYTHON`), logs to `~/Library/Logs/PentecostBox/first-run.log`, and restarts the server when it succeeds.
It needs the internet once, plus `git`, `cmake` and the Xcode command line tools (whisper.cpp is built from source). Which
languages are fetched is up to the server's defaults; the script and the app never hard-code a list (`--langs LIST` overrides it
when you run the script by hand).
Until it has run, the server uses the built-in `cpu-smoke` test profile (stand-ins, no translation).
`site.toml.example` shows the alternative: pointing the server at whisper.cpp and Ollama you run yourself.

**Still open (needs a Mac):** run it end to end on a real Mac mini (the menu item is written but never compiled or run, and shows
only a status line, not a progress bar); confirm the helper programs run (Apple Silicon needs at least an ad-hoc signature, and anything inside the signed app must be signed
with the app); a `darwin` case in `hw/probe.py`; memory sizing for 8 GB Macs (the 4B translator is the starting guess).

## Test on the Mac mini

Do this on a **clean user account or a different Mac from the one that built it**, with the .dmg downloaded the way users will
get it (AirDrop, browser or a USB stick; Gatekeeper only checks files that were "downloaded", so a plain copy from your own build
folder proves nothing).

1. **Gatekeeper.** Open the .dmg, drag the app to Applications, open it. Expect a normal "downloaded from the Internet — Open?"
   dialog with your organization's name as the developer, and no "cannot be opened" or "damaged" message. Terminal check:
   `spctl -a -vv /Applications/PentecostBox.app` prints "accepted" and "source=Notarized Developer ID".
   Test once with Wi-Fi off too (the stapled ticket should still pass).
2. **Menu bar.** The flame icon appears (no Dock icon). The menu says "Starting..." and then "Running" within a minute.
   On a fresh Mac the menu also says "Models not downloaded yet": see "First run" under Models.
3. **Microphone prompt.** On first launch macOS asks for microphone access for **Pentecost Box**. Click Allow. Then check
   *System Settings > Privacy & Security > Microphone* lists Pentecost Box. If it was denied, the menu item says "Microphone: blocked
   (open Settings)". Start a session in the console with `audio.input = "default"` and speak; the level meter should move.
   **If the meter stays flat with no error**, the usual cause is a missing `audio-input` entitlement on `python3.12`:
   run `codesign -d --entitlements - /Applications/PentecostBox.app/Contents/Resources/python/bin/python3.12`.
4. **Local Network prompt.** On first launch, or when the first phone connects, macOS may ask to "find and connect to devices on
   your local network" (the text in `NSLocalNetworkUsageDescription`). Click Allow. Then open the **phone address from the menu**
   on a phone on the same Wi-Fi. If the page loads on the Mac but not on the phone, check
   *System Settings > Privacy & Security > Local Network* and the Mac's firewall (*Network > Firewall*, allow incoming for Pentecost Box).
   (The exact prompt behavior for a child process that only *accepts* connections is **unverified**; this is the item most likely
   to need a tweak.)
5. **Quit.** Choose *Quit Pentecost Box*. In Terminal, `pgrep -fl pentecost_box` should print nothing.
6. **Crash recovery.** In Terminal run `pkill -f "pentecost_box serve"`. The menu should say "Restarting" and return to "Running".
7. **Logs.** *Show Logs* opens `~/Library/Logs/PentecostBox`; `server.log` should show the start line and the server output.

## Troubleshooting notarization

If notarization fails, `scripts/notarize.sh` prints Apple's log automatically. To fetch it again:
`xcrun notarytool log <submission-id> --key "$ASC_KEY_PATH" --key-id "$ASC_KEY_ID" --issuer "$ASC_ISSUER_ID"`

| Apple's message | Likely cause and fix |
|---|---|
| "The binary is not signed with a valid Developer ID certificate" | Signed with "Apple Development" or ad-hoc, or the wrong certificate. Use **Developer ID Application**. Check `SIGN_IDENTITY`. |
| "The signature does not include a secure timestamp" | A file was signed without `--timestamp` (often a file the script did not see, or the machine was offline while signing). Re-run `sign-app.sh` online. |
| "The executable does not have the hardened runtime enabled" | A file was signed without `--options runtime`, or a package added a file after signing. Re-run `assemble-app.sh` then `sign-app.sh`; do not modify the app after signing. |
| "The binary uses an SDK older than 10.9" | An old library from a wheel. Look at the path in the log and upgrade or drop that package. |
| "The signature of the binary is invalid" / "not signed at all" for a path inside `Resources/python` | That file was missed by the signing scan (it was not named `.so`/`.dylib` or marked executable). Add its pattern in `sign-app.sh`. |
| Files inside a nested archive (`.zip`, `.whl`, `.egg`, `.jar`, `.tar.gz`) not signed | Notarization looks **inside** archives. Delete the archive from the bundle or unpack and sign what is inside. |
| "The binary is not signed" for a `.a` or text script | Usually a mis-detected file. Delete unused files in `assemble-app.sh`. |
| `get-task-allow` entitlement present | The app was built with a Debug/development signature. Build Release and sign with `sign-app.sh`. |
| Status "Invalid" but no detail | Run `notarytool log` (above). `notarytool submit` can exit 0 even when Invalid; the script checks the status itself. |
| `HTTP 401` / "Invalid credentials" | Wrong `ASC_KEY_ID`, `ASC_ISSUER_ID` or a damaged key file; the key must be a **team** key with Developer or Admin access. |
| "You must first sign the relevant contracts" | The Account Holder must accept the latest Apple Developer Program License Agreement at developer.apple.com. |
| Stuck "In Progress" for hours | Apple sometimes queues new teams. Check `xcrun notarytool history ...` and wait; first submissions can be slow. |

After a successful run, if Gatekeeper still says "damaged" or the app will not open:
- `xcrun stapler validate <file>` must say "The validate action worked!".
- `codesign --verify --strict --verbose=2 <app>` must be quiet. If it complains about "code object is not signed at all" for something under
  `Resources/python`, that file was missed (see the table).
- If the app opens but the server never starts: check `~/Library/Logs/PentecostBox/server.log` for "code signature ... not valid for use
  in process" (a library-validation problem: keep `disable-library-validation`) or a crash with `EXC_BAD_ACCESS` near `mprotect`
  (keep `allow-unsigned-executable-memory`).
- The Python runtime sits in `Contents/Resources/python`. This is common for embedded Python and should notarize, but it is
  **untested here**. If Apple's checker or `codesign --strict` objects to code in `Resources`, the fix is to move the runtime into
  `Contents/MacOS/` (a `python-runtime` folder) and update the path in `AppPaths.swift` and the scripts.

## Facts about the server

These facts were checked against the server code and kept from an earlier, shorter version of this file:

- Data folder: `PBOX_DATA_DIR` or `pbox --data-dir DIR serve` (the option goes **before** `serve`). Port: `pbox serve --port N`
  (the app uses `PBOX_PORT` instead); `--https-port 0` turns HTTPS off.
- Health check is `GET /healthz` (200, "ok", no sign-in). `/health` is a 404.
- `SIGTERM` stops the server in about a second with a normal exit, which is what the app sends on quit.
- **The macOS firewall question, in plain words.** The first time the app starts, macOS may ask: *"Do you want the application
  Pentecost Box to accept incoming network connections?"* Click **Allow**. It lets phones on the Wi-Fi reach the box. It does not open
  the box to the internet. (This is the macOS application firewall, separate from the Local Network prompt below.)
- Licensing of the Mac runtimes (checked 2026-12-07 by the repo owner): whisper.cpp, llama.cpp, Ollama, faster-whisper, mlx-whisper
  MIT; py2app MIT or PSF; Briefcase BSD-3-Clause; python-build-standalone build scripts MPL-2.0 (CPython is PSF); Piper on PyPI 1.3+ is GPL-3.0-or-later.
- The profile is wired in as `pentecost_box/profiles/mac-apple-silicon.toml` with manifest entries (untested on a Mac).
- Things that would still need the code owner: a `darwin` hardware probe, a download progress callback, and an optional `/health` alias.

## What is tested and what is not

| Checked on a Linux machine | Result |
|---|---|
| `shellcheck -x -S style scripts/*.sh` (ShellCheck 0.11.0) | clean |
| `bash -n` on every script | clean |
| `actionlint` 1.7.7 on the GitHub workflow (with ShellCheck) | clean, except "macos-26 is unknown" (that actionlint version is older than the macOS 26 runner label; the label is valid on GitHub) |
| YAML parse of `codemagic.yaml`, the GitHub workflow and `project.yml`; plist parse of `Info.plist` and both entitlements files | OK |
| `shellcheck -x -S style` and `bash -n` on `scripts/codemagic-build.sh` | clean |
| Python download: sha256 of the pinned archive recomputed after download | matches (`7c7fd980...5381`) |
| Server package list (`requirements-macos.txt`) installed in a clean Python virtual environment, then `pbox selftest` and `pbox serve` + `/healthz` with the `cpu-smoke` profile | passed (on Linux/x86, Python 3.13; `sounddevice` cannot load here because Linux has no PortAudio, which the macOS wheel includes) |
| `site.toml.example` loaded by the server's own settings loader | loads (it no longer sets `source_language`; the server's default applies) |
| `sign-app.sh` in dry-run mode against the real Python tarball unpacked into a fake .app | found the 3 Mach-O files and listed them deepest-first with the interpreter getting its entitlements and the app last |
| Pillow opens every app-icon PNG, the 1024 master, the menu-bar @1x/@2x PNGs, and `AppIcon.icns` | all open; 10 icon sizes match the catalog; ICNS contains icp4–icp6 and ic07–ic14; 1024 corners are transparent |
| `Contents.json` for the app icon, the menu-bar imageset, the four color sets, and the catalog | valid JSON; menu-bar set is marked `template` |
| YAML parse of `project.yml` (with `Assets.xcassets` and `ASSETCATALOG_COMPILER_APPICON_NAME`) and plist parse of `Info.plist` (`CFBundleIconName` / `CFBundleIconFile`) | OK |
| Swift sources (including `ModelSetup.swift` and its menu item): balanced braces/parens; `Image("MenuBarFlame")` is a template; SF Symbol removed; `PBoxColor` hex comments match the sampled values | syntax-plausible only — not compiled |
| `bash -n` and `shellcheck -x -S style` (run from `scripts/`) on `assemble-app.sh` (now also copies the first-run scripts into the app) and `first-run-models.sh` | clean |

**Not tested at all (needs a Mac):** the Swift code (never compiled; expect small compile fixes), the app icon in the Dock, Finder and About panel, the menu-bar template glyph and status tints, XcodeGen generation, `xcodebuild`,
installing the macOS wheels (arm64 wheel availability for every package at the pinned Python), embedding Python and running it from inside
the bundle, real `codesign`, notarization, stapling, `spctl`, the disk image, the microphone and Local Network prompts, how
macOS treats a child process that accepts LAN connections, whether `allow-unsigned-executable-memory` and
`disable-library-validation` are needed, whether the `Resources/python` layout passes notarization, the GitHub workflow itself (never run), the Codemagic workflow itself (never run; `keychain` helpers and
Xcode 26.6 on their M2 image are unverified here), the Xcode path `/Applications/Xcode_26.6.app` on the GitHub runner, and long-running stability.

## Known gaps and notes for the repo owner

- `pyproject.toml` now says Apache-2.0 (fixed in the repo prep pass).
- The Mac profile exists now (see Models). The app has a menu item that calls the first-run script; it is untested.
- The Fire from Heaven icon, menu-bar glyph and brand colors are in the asset catalog, but they have not been seen on a Mac (Dock, Finder, menu bar, About panel).
- No "launch at login" yet; add `SMAppService.mainApp.register()` once the app is proven. A church Mac mini probably wants it.
- No automatic updates (and none should be added without thought: field boxes must stay offline). Update by installing a new .dmg.

## How this was produced

The Swift app, scripts, entitlements, Codemagic file and branding assets were written and linted on a Linux machine, with no Mac,
no Xcode and no Apple certificate, so none of it has been compiled or run on a Mac. In short:

1. The server's entry point and settings were read from the code (`python -m pentecost_box serve`; `PBOX_DATA_DIR`, `PBOX_PORT`,
   `PBOX_PROFILE`; port 8080, HTTPS 8443; health check `/healthz`). A Python runtime was pinned (python-build-standalone,
   CPython 3.12, sha256 checked) and the Mac package list was installed and smoke-tested in a clean Linux environment.
2. Shell scripts were linted with ShellCheck, the GitHub workflow with actionlint, and every YAML and plist file was parsed.
   Signing was exercised only in dry-run mode against a fake app bundle.
3. Icons were generated with `branding/build_icons.py` from the approved art in `branding/source/` and inspected as images.
4. Codemagic and GitHub settings were checked against their public documentation as of 7 Dec 2026.

The first real build on a Mac or on Codemagic is the next step; expect small Swift compile fixes.

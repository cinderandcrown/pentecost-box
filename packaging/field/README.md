# Linux field box (scaffolding)

**Status: plan and scaffold. Not built, not tested on a real Jetson or mini PC.**

Targets: Jetson Orin Nano Super (JetPack 6, Python 3.10), ASUS GX10 / DGX Spark (DGX OS), and an Ubuntu mini PC with an RTX card.

## Step 1: one-line installer (planned)

```bash
# Needs internet once. For a box that will never see the internet, use the install drive instead.
curl -fsSL https://github.com/cinderandcrown/pentecost-box/releases/latest/download/install-field.sh | sudo bash
```

`install-field.sh` (in this folder) is the draft. It creates a `pentecost` user, installs the app into
`/opt/pentecost-box`, installs the systemd unit from `install/systemd/pentecost-box.service`, downloads and verifies the
models, runs the self test, and starts the service. Read any script before you run it from the internet. Release builds will publish its SHA-256.
Today the existing `install/install.sh` (from the install drive) is the working path.

## Step 2: flashable image (plan)

1. Build with `build-image.sh` (a plan, not a script yet): start from the vendor image, run the installer offline, preload the bundle, trim and compress.
2. First boot: the box picks its profile, makes its Wi-Fi network (or waits for the travel router), and shows the console address.
3. Optional **sealed** image and **discreet** mode. The existing `install/make-usb.sh` already has sealing and discreet options.

Open questions: NVIDIA's terms for redistributing a JetPack-based image (we may only be allowed to ship a script that applies on top of the official image), image size, secure boot and disk encryption defaults, and the Piper licensing decision in [../../docs/INSTALLER_PLAN.md](../../docs/INSTALLER_PLAN.md).

## Safety defaults

Field mode, no telemetry, web port only on the LAN, model servers on 127.0.0.1, a neutral Wi-Fi name. See [../../docs/FIELD_SETUP.md](../../docs/FIELD_SETUP.md).

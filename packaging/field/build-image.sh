#!/usr/bin/env bash
# PLAN ONLY, not implemented. Outline of a flashable-image build for a field box. Do not run.
set -euo pipefail
echo "build-image.sh is a plan, not a working script. See packaging/field/README.md." >&2
cat >&2 <<'PLAN'
1. Start from the vendor image (JetPack 6 for Jetson Orin Nano; Ubuntu LTS for a mini PC).
2. Mount it, chroot, run packaging/field/install-field.sh with a preloaded bundle (no internet).
3. Enable pentecost-box.service; set a neutral hostname and Wi-Fi name.
4. Optionally seal the payload (install/make-usb.sh --seal) and enable disk encryption.
5. Shrink, compress, write SHA-256, test on a real device, then publish (needs Nicholas's approval).
PLAN
exit 2

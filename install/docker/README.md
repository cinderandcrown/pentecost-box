# Pentecost Box with Docker Compose

For a Linux computer or server that already runs Docker. Most churches should use the one-command install in
[docs/START_HERE.md](../../docs/START_HERE.md) instead.

```bash
git clone https://github.com/cinderandcrown/pentecost-box.git && cd pentecost-box
docker compose -f install/docker/compose.yaml up -d                                     # processor only
docker compose -f install/docker/compose.yaml -f install/docker/compose.gpu.yaml up -d   # NVIDIA card (needs the NVIDIA Container Toolkit)
docker compose -f install/docker/compose.yaml logs -f box                              # watch the first-start downloads
```

Then open `http://<this computer>:8090/console`. Phones open `http://<this computer>:8090/`.

- Two containers: `ollama` (translation; no port is published, only the box can reach it) and `box` (Pentecost Box on 8090,
  and 8443 for the phone-as-microphone page).
- The first start runs `install/easy/setup_box.py --docker`: it picks models for the hardware it sees and downloads them
  into the `pbox` and `ollama` volumes, with the same SHA-256 checks. Later starts skip that.
- Choose a tier or languages with environment variables, for example `PBOX_TIER=nvidia-8gb PBOX_SETUP_ARGS="--langs en,es"`.
- A microphone or sound card on the host: uncomment `devices: /dev/snd` in `compose.yaml`. Otherwise use a phone as the
  microphone, or the soundboard into a USB audio interface on the host.
- The box container runs as a normal user (uid 1000), not root.

**Status:** written and its YAML checked; it has **not** been run with Docker yet (the test computer had no Docker).

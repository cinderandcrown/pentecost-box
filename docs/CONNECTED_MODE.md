# Network modes: FIELD (default) and CONNECTED (design only)

Status: **FIELD mode is built and enforced. CONNECTED mode is a design. Nothing connects out.**
No relay, tunnel or hosting has been signed up for, deployed or paid for.

## Field mode (default)

- `box.network_mode = "field"` is the default in every profile.
- The box never opens outbound connections: no relay, no telemetry, no update checks.
  Everything (models, Bibles, fonts, icons, QR codes, certificates) is local.
- **Hard gate, checked at startup** (`config.check_network_mode`, called by `load_settings` and
  again by `Runtime.__init__`):
  - an unknown mode is refused;
  - `connected` on a **field profile** is refused. A field profile is one where `box.mode = "field"`,
    `box.rig = "field"`, or the profile name starts with `field-` (e.g. `field-jetson-orin-nano`);
  - a `relay_url` set while in field mode is refused, so a stray URL cannot slip in;
  - the console's settings API refuses to change `network_mode` at all (edit `site.toml` and restart).
- Tests: `tests/test_pulpit_https_mode.py` (`test_network_mode_*`).
- The console shows a badge: **Field mode · offline** (green) or **Connected mode** (amber).

## Connected mode (opt-in, open countries only, NOT built)

Purpose: let people outside the room follow along (for example family abroad) and receive
optional software updates, in places where being online is safe.

### Principles

1. **Outbound only.** The box dials out to a relay; no inbound port is opened on the church network.
2. **Off by default and impossible on field profiles.**
3. **Captions and audio only.** The relay never sees the console, the PIN, the vault or saved sessions.
4. **Explicit per-service opt-in** in the console, with a visible "online" badge for the operator.
5. **Updates are signed** and only applied when the operator presses a button; never automatic.

### Architecture

```
 phones in the room ──LAN──► Pentecost Box ──(outbound TLS / WebSocket)──► Relay ──► remote listeners
                                  │                                          ▲
                                  └── console (LAN only, never relayed) ─────┘ (no path)
```

The box would publish the same caption and audio events the local listener page receives
(`caption`, `scripture`, `state`, mu-law audio frames) into one outbound WebSocket. The relay fans
them out to remote browsers that open a relay URL with a per-service code.

### Relay options

| Option | How it works | Pros | Cons |
|---|---|---|---|
| **A. Self-hosted relay on a small VPS** | A tiny fan-out server (the box's own listener hub, run as a relay) on a rented Linux VM; the box connects to it with a box token | Full control; can be end-to-end encrypted; no third party sees content if E2E | Someone must run, patch and pay for the VM |
| **B. Cloudflare Tunnel** (`cloudflared` on the box) | `cloudflared` makes outbound-only connections to Cloudflare and publishes a hostname mapped to a local port | No VM to manage; no inbound ports; DDoS protection | Cloudflare terminates TLS, so it can see the content unless the app adds E2E; needs a Cloudflare account and a domain; exposes a local port, so it must point at a relay-only listener, never the console |
| C. Managed WebSocket / pub-sub service | Box publishes to a hosted channel | Little to run | Third party sees content without E2E; vendor lock-in |

Recommendation for a first version: **A (self-hosted relay)** for the cleanest privacy story, or
**B** if nobody can maintain a server, with the tunnel pointed at a separate relay-only port that
serves only the read-only listener stream.

### Authentication

- **Box → relay:** a long random box token (or mTLS client certificate) created at enrollment,
  stored in the box vault, rotatable from the console. The relay accepts one publisher per service.
- **Remote listener → relay:** a short per-service join code or signed link that expires when the
  service ends. No accounts, no tracking cookies.
- **Console:** never reachable through the relay or tunnel.

### End-to-end encryption concerns

- With TLS alone, the relay operator (or Cloudflare in option B) can read captions in transit.
- E2E option: the box derives a per-service key, puts it in the **URL fragment** of the share link
  (`#k=…`, which browsers never send to servers), and encrypts each caption and audio frame with
  AES-GCM before sending. The relay only forwards ciphertext. The remote page decrypts with
  WebCrypto.
- Limits: whoever has the link can read; metadata (timing, sizes, IP addresses of remote
  listeners) is still visible to the relay; a compromised relay could serve a modified page unless
  the page is pinned or served from the box's own signed bundle.
- Even "open" countries can change. The operator must decide per service, and field profiles stay locked.

### Updates (connected mode only)

- Signed update bundles (the existing `bundle` seal/verify path), downloaded on request and
  verified before install; a manual "Install" step; easy rollback. Never in field mode.

### Cost ranges (sourced, checked 2026-12-07)

| Item | Price | Source |
|---|---|---|
| Small VPS for a relay (e.g. DigitalOcean Basic Droplet) | from **$4/month** (512 MiB, 500 GiB transfer) to **$6/month** (1 GiB, 1,000 GiB transfer) | digitalocean.com/pricing/droplets |
| Cloudflare Tunnel | **$0**: every account includes 1,000 tunnels; more cost $4.50 per tunnel per month | developers.cloudflare.com/tunnel/features/tunnels-for-platforms |
| Domain name for option B | varies by registrar and TLD; **not sourced here** | — |

Bandwidth estimate (not sourced; arithmetic): one mu-law 16 kHz audio stream is about 16 kB/s,
so roughly 58 MB per listener-hour of audio; captions are negligible.

### What needs maintainer approval before any of this is built

1. Building connected mode at all (code that can open an outbound connection).
2. Choosing a relay option (A, B or C).
3. Any signup, account creation, domain purchase or hosting spend (VPS, Cloudflare, registrar).
4. Enabling connected mode on any specific box (never on field profiles).
5. Turning on update checks.

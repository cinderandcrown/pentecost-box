# Field setup: Pentecost Box with no internet

The box and the phones only need a local Wi-Fi network. Nothing goes out to the internet: in
**field mode** (the default) the box makes no outbound connections, sends no telemetry and checks
for no updates. The setting is checked at startup and cannot be switched off on field profiles
(see `docs/CONNECTED_MODE.md`).

## What you need (generic, buy nothing specific)

| Part | Requirement |
|---|---|
| The box | the Pentecost Box computer for your rig profile, with its power supply |
| Travel router | any small Wi-Fi router that works with **no internet uplink**, has a web admin page, and supports **DHCP reservations** (or a static IP). Routers that run OpenWrt also allow the "every name goes to the box" DNS trick below. 5 GHz helps in crowded rooms. |
| Cable | one Ethernet cable from the box to the router's LAN port (more reliable than box Wi-Fi) |
| Pulpit phone (optional) | any recent iPhone (iOS 16.4+) or Android with Chrome, a charger, and a stand or clip |
| Power | a power strip; a UPS or battery bank if the power is unreliable |

Rule of thumb: plan on one access point per 30–40 listener phones. For a big room, add a second
access point on the same network (as an "access point" or "mesh" node, not a second router).

## 1. Router

1. Power the router with **nothing on its WAN/internet port**. Some routers complain "no internet"; ignore it.
2. Set the Wi-Fi name and password. In field mode, pick a neutral name (the console's Privacy view
   holds the neutral name it prints on the QR card).
3. Turn off any "internet check", "auto-update" or cloud-account features you can.
4. Plug the box into a LAN port.

## 2. Give the box a fixed address

Phones find the box by address, so it must not change between services.

- **Best: DHCP reservation.** In the router's admin page, find the box in the client list and
  "reserve" or "bind" its address (for example `192.168.8.10`).
- **Or: static IP on the box.** Use an address outside the router's DHCP pool, with the router as gateway and DNS.

Then put the address in `data/site.toml` only if you want the QR card to show a specific address;
otherwise the box detects it.

## 3. Bind and ports

In `data/site.toml`:

```toml
[box]
host = "0.0.0.0"        # the listener page on the local network (port 8090 by default)
https = true            # secure link for the pulpit phone (port 8443 by default)
https_host = ""         # "" = same as host; "127.0.0.1" keeps HTTPS on the box only
network_mode = "field"  # default; never online
```

On Windows, allow **only** these two ports, on the **Private** profile, from the **local subnet**:

```powershell
New-NetFirewallRule -DisplayName "Pentecost Box web" -Direction Inbound -Protocol TCP -LocalPort 8090 -Action Allow -Profile Private -RemoteAddress LocalSubnet
New-NetFirewallRule -DisplayName "Pentecost Box HTTPS (pulpit)" -Direction Inbound -Protocol TCP -LocalPort 8443 -Action Allow -Profile Private -RemoteAddress LocalSubnet
```

The model servers (Whisper, Ollama, llama.cpp) always stay on `127.0.0.1`.

## 4. "Open the page by itself" (captive-portal style)

Phones test for internet by fetching special addresses (for example `/generate_204` or
`/hotspot-detect.html`). The box answers all of these with a redirect to the listener page. For
this to work, the phone's DNS lookups must reach the box:

- **Router with custom DNS (OpenWrt/dnsmasq):** point every name to the box, e.g.
  `address=/#/192.168.8.10`, and add `pentecost.box` too. Phones then show "Sign in to network",
  and tapping it opens the language picker.
- **Router without custom DNS:** the redirect does not trigger by itself. Use the printed QR card
  (Wi-Fi QR, then page QR). This always works.

Honest limit: iOS and Android change their probe behavior between versions; treat the automatic
popup as a bonus and the QR card as the real path.

## 5. The pulpit phone (phone as the microphone)

Browsers only allow the microphone on a secure (HTTPS) page. The box makes its own small
certificate authority (CA) on first start, stored at `<install_dir>/tls/` (Windows:
`C:\ProgramData\PentecostBox\tls`), never in the repo. The CA is **name-constrained**: it can
only vouch for private addresses (10/8, 172.16/12, 192.168/16, 127/8), `localhost` and
`pentecost.box`, so installing it cannot be abused to impersonate a real website.

Once per pulpit phone:

1. Join the box's Wi-Fi and open `http://<box-address>:8090/setup`.
2. Tap **Download certificate** and follow the iPhone or Android steps on the page:
   - **iPhone:** Safari → Allow → Settings › Profile Downloaded › Install → Settings › General ›
     About › Certificate Trust Settings → turn on "Pentecost Box Local CA".
   - **Android:** Settings › Security › Encryption & credentials › Install a certificate › CA
     certificate → choose `PentecostBox-CA.crt`. Use Chrome (Firefox ignores user CAs by default).
3. Compare the fingerprint shown on `/setup` with the one in the console's status if you want to be sure.
4. Scan the **Pulpit microphone** QR (`https://<box-address>:8443/pulpit`), sign in with the admin PIN, tap **Start**.

During the service:

- In the console, choose **Pulpit phone** as the input and press Start, or just tap Start on the
  pulpit page (it starts translation on the phone's input if nothing is running).
- Keep the pulpit page **on screen**. The page holds a Wake Lock to stop the screen sleeping.
- Turn on Do Not Disturb and plug the phone in.
- If Wi-Fi drops, the page reconnects by itself and the session keeps running; the box fills the
  gap with silence and the "no sound" alert fires if it lasts.

If the box's address changes, the server certificate is re-issued automatically on the next
start. The CA stays the same, so phones do not need to reinstall anything.

## 6. Listeners

Listeners need nothing installed. They join the Wi-Fi, scan the QR, pick a language, and read or
tap **Listen**. The listener page stores nothing on the phone (no cookies, no local storage).

iPhone limits to tell people:

- Live audio pauses when the screen locks. Turning on **Keep playing when locked** switches to a
  plain audio stream that keeps playing in the pocket, with about 2 seconds more delay.
- "Keep screen on" needs iOS 16.4 or newer.
- A phone call or Low Power Mode can pause the page; reopening it reconnects.

## 7. Checklist before the service

- [ ] Router on, box plugged in, box address reserved
- [ ] Console shows **Field mode · offline** and all health pills green
- [ ] Test input in Setup (level reaches the gold part)
- [ ] One phone opens the QR page and sees captions
- [ ] Pulpit phone (if used): certificate installed, page on screen, Do Not Disturb, charger

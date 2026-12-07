# Security policy

## Reporting a vulnerability (private)

Please **do not open a public issue** for a security problem.

1. Use GitHub's **private vulnerability reporting** (the "Report a vulnerability" button on the Security tab) once the repository is public, or
2. Email **info@cinderandcrown.com** with the subject "Pentecost Box security".

Include what you found, how to reproduce it, the version, and your profile. Do not include real names, locations, congregation details or recordings.
We aim to acknowledge a report within a few days. This is a small team; we cannot promise a fixed response time or a bug bounty.

## Supported versions

Only the latest release is supported. The project is pre-release (v0.1.0).

## Closed-country and high-risk use

Pentecost Box is designed to leave as little trace as possible, but **no software can guarantee anyone's safety**. Read this before using it where believers are watched.

1. **Use Field mode.** It is the default. It makes no outbound connection, sends no telemetry and checks for no updates. Connected mode (not built yet) is refused on field profiles.
2. **Keep it off the internet.** Use a travel router with nothing plugged into its internet port. Do not connect the box to any network that reaches the internet.
3. **Device hygiene.**
   - Use memory-only mode if you do not need saved transcripts.
   - Set a long console PIN. Learn **Privacy > Quick wipe** before you need it. It destroys the key first, so saved sessions become unreadable at once.
   - Use a neutral Wi-Fi name. Turn on **Radio off** when the box should be silent.
   - Phones remember Wi-Fi networks. Listeners should forget the network afterwards.
   - Keep the system and drive encrypted. Do not leave the box unattended.
4. **Radio signals can be detected,** and listeners' phones may already be monitored. The box reduces risk; it cannot remove it.
5. **Do not put identifying data in issues, logs or screenshots:** no names, faces, addresses, GPS locations, Wi-Fi names, serial numbers or recordings of a real service.
6. **Legal.** Sending equipment into sanctioned countries can break export and sanctions rules, even for ministry work. Get legal advice before travel.
7. **Audio.** The pulpit-phone feature uses a certificate made on the box. Install it only on phones you control. The certificate can only vouch for private network addresses.

## What we do to protect the box

- Model servers bind to `127.0.0.1`; only the web port listens on the network.
- Saved sessions and the vault are encrypted on the box; quick wipe removes them.
- No accounts, no cookies and no local storage on listener phones.
- The repository is scanned for secrets (gitleaks) and dependencies are monitored (Dependabot, CodeQL once the repository is public).

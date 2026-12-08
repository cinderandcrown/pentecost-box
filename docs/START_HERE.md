# Start here

**Pentecost Box turns one computer into live translation for your church.** The pastor speaks. People in the seats
read and hear the sermon in their own language on their own phones. It works with no internet, and nothing about
your service goes online.

This page is for the volunteer who sets it up. You do not need to be technical. It takes about an hour the first
time, mostly waiting for downloads.

> **Status:** Pentecost Box is pre-release (v0.1.0). Only the RTX 4080 setup has been measured. Other computers are
> estimates. Translation is by machine and has not yet been checked by native speakers. Please send us what you find.

## 1. What you need

### A computer

Pick one. Prices change; these are rough guides, not quotes.

| Choice | What to get | Good for |
|---|---|---|
| **Recommended** | A Windows 11 desktop PC with an **NVIDIA RTX graphics card with 16 GB** (for example an RTX 5060 Ti 16 GB or RTX 4060 Ti 16 GB), 32 GB memory, a 1 TB SSD | Most churches. Several languages at once (estimate: 3 to 6) |
| **Already have a gaming PC** | Any PC with an NVIDIA RTX card with 8 GB or more (16 GB is better). An RTX 4080 is the one setup we have measured: captions about 0.7 s behind (median), three languages at once with no errors | Use what you have |
| **Just trying it out** | An Apple Silicon Mac (M1 or newer, 16 GB or more), or any PC with 16 GB memory and no NVIDIA card | Seeing how it works. One or two languages, slower. Not yet tested by us on a Mac |
| **Large church, many languages** | ASUS Ascent GX10 / NVIDIA DGX Spark (128 GB) | 10 or more languages (estimate). Uses the install-drive setup, see [INSTALL.md](INSTALL.md) |

You also need about **20 GB of free disk** and the internet **once**, for the downloads. After that it runs offline.

### Wi-Fi for the phones

- A **separate Wi-Fi access point or travel router**, plugged into the computer with a network cable, is best.
  One good access point handles about 100 to 150 listeners in a large room (estimate; test it in a full service).
- For 8 people or fewer, the computer's own hotspot can work.
- The phones and the computer must be on the **same** Wi-Fi.

### Sound from the pastor

- Best: a cable from your **soundboard** (an aux or record output) into the computer, or a small **USB audio interface**.
- Or a USB microphone near the pulpit.
- Or a spare **phone at the front** used as the microphone (no cable).

## 2. Install it (one command)

Open the program named below, paste the line, and press Enter. It checks your computer, shows a plan, asks once,
then does the rest. It installs for your user only and does **not** need an administrator password.

**Windows** (open **PowerShell** from the Start menu):

```powershell
irm https://raw.githubusercontent.com/cinderandcrown/pentecost-box/main/install/easy/install.ps1 | iex
```

**Mac or Linux** (open **Terminal**):

```bash
curl -fsSL https://raw.githubusercontent.com/cinderandcrown/pentecost-box/main/install/easy/install.sh | bash
```

No PowerShell? On the project page on GitHub press **Code, Download ZIP**, right-click the ZIP and choose
**Extract All**, open the folder, then double-click **Install Pentecost Box (Windows).cmd** in the *install\easy* folder.
If Windows says **"Windows protected your PC"**, press **More info, Run anyway**. The program is open source and you
can read every line of it.

Already downloaded the project? Run `install\easy\install.ps1` (Windows; or double-click
`install\easy\Install Pentecost Box (Windows).cmd`) or `bash install/easy/install.sh` (Mac, Linux).

What it does, in plain words:

1. Checks your computer: memory, disk, graphics card.
2. Picks the right speech and translation models for it, and tells you before it starts.
3. Downloads them (several GB) and checks every file, so a broken download is caught.
4. Installs **Ollama**, the free program that runs the translator on your computer, if you do not have it.
5. Puts a **Pentecost Box** shortcut on your desktop (on Windows also a **Stop Pentecost Box** one), starts it, and opens the control screen.

Questions you may see:

- **Windows: "Allow access?" for Python.** Tick **Private networks**, untick Public, press **Allow**. This lets phones on
  your church Wi-Fi reach the box. It does not open the box to the internet.
- **Mac: "Accept incoming network connections?"** Press **Allow**, for the same reason.
- **"Install Ollama now?"** Press Enter for yes.

You can run the same command again at any time. It only does what is missing. To see the plan without changing
anything, add `--dry-run` (Windows, from the downloaded folder: `install\easy\install.ps1 --dry-run`; Mac/Linux: `bash install/easy/install.sh --dry-run`).
Windows, without downloading first: `& ([scriptblock]::Create((irm https://raw.githubusercontent.com/cinderandcrown/pentecost-box/main/install/easy/install.ps1))) --dry-run`.
If something else already uses port 8090 (for example another Pentecost Box), the installer says so; add `--port 8091` to use another port.

Prefer Docker on a Linux server? See [install/docker](../install/docker/README.md).

## 3. Set it up (10 minutes, once)

Double-click **Pentecost Box** on the desktop. The control screen opens in your browser. A setup guide walks you
through it:

1. Choose a **PIN** (6 or more digits). Write it down.
2. Type your **church name**.
3. Leave the preacher's language on **Auto-detect**.
4. Tap the **languages** your listeners need.
5. Choose the **microphone**, and press **Test the sound**.
6. You get two **QR codes**: one joins the Wi-Fi, one opens the listening page. Print them.

Watch it done: [Set up Pentecost Box for the first time](tutorials/01-first-time-setup.md) (video and steps).

## 4. Your first Sunday

**The week before**

- [ ] Do a practice run: press Start, have someone speak, and check the words on two or three phones.
- [ ] Print the **QR card**, a **poster** and **table tents** ([how](tutorials/06-print-quick-start.md)).
- [ ] Print the **Quick Start page** and keep it by the computer.
- [ ] Ask one or two bilingual members to listen and tell you how the translation reads.

**Sunday morning, 30 minutes before**

- [ ] Turn on the Wi-Fi router, then the computer. Double-click **Pentecost Box**.
- [ ] Type your PIN. Check the **sound level** moves when someone speaks at the pulpit.
- [ ] Put the QR cards out. Say a short welcome: "Scan this to hear the sermon in your language."

**During the service**

- [ ] Press **Start** when the pastor begins. Watch for green lights under "Is everything working?".
- [ ] Press **Stop** at the end.

Watch it done: [Run a Sunday service](tutorials/02-sunday-service.md) and [Listen on your phone](tutorials/03-listener-phone.md).

## 5. If something goes wrong

| What you see | Try this |
|---|---|
| The shortcut does nothing | Wait one minute (it starts the translator first), then try again. Restart the computer if needed. |
| No words appear | Look at the sound level bar. Check the cable and the input you chose. Press **Test the microphone** under **Get ready**. |
| A phone cannot open the page | Is the phone on the box's Wi-Fi? Scan the second QR code again. Turn off mobile data. |
| The phone says "no internet" | That is normal. Choose **stay connected**. |
| No sound on a phone | Tap **Listen**, and turn the volume up. On iPhone, turn on **Keep playing when locked**. |
| Captions are slow | Use fewer languages at once. Close other programs. |
| Anything else | Ask **Help** on the control screen, or see [When something goes wrong](tutorials/05-troubleshooting.md) and [SUPPORT.md](../SUPPORT.md). |

**Start fresh:** run the install command again. Your PIN, settings and saved services are kept.

**Stop it completely:** on Windows double-click **Stop Pentecost Box** on the desktop. Closing the browser tab does not stop it.

**Remove it:** delete the `PentecostBox` folder (Windows: `%LOCALAPPDATA%\PentecostBox`; Mac/Linux: `~/PentecostBox`)
and the desktop shortcuts. Ollama is removed like any other program (Linux: it lives inside the same folder).

---

Pentecost Box by Cinder and Crown LLC — [cinderandcrown.si](https://cinderandcrown.si). Free and open source (Apache-2.0).

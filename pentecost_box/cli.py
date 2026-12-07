"""pbox: the Pentecost Box command line.

  pbox serve                      run the box (the installer sets this up as a service)
  pbox doctor                     check this computer and estimate how many languages it can carry
  pbox selftest                   quick end-to-end test with stand-in models
  pbox bench sermon.wav           the Pentecost Bench
  pbox bundle build|verify|seal|unseal|install
  pbox bible import|list|import-all
  pbox licenses                   what ships in a bundle and under which license
  pbox qr                         show the join address and a QR code in the terminal
  pbox wipe [--full]              quick wipe from the terminal (asks for the PIN)
"""
from __future__ import annotations

import argparse
import asyncio
import getpass
import json
import logging
import sys
from pathlib import Path

from . import __version__
from .config import list_profiles, load_settings


def _settings(a):
    return load_settings(getattr(a, "profile", None), getattr(a, "data_dir", None))


def cmd_serve(a) -> int:
    import uvicorn
    from .runtime import Runtime
    from .server.app import create_app
    s = _settings(a)
    if a.port:
        s.box.http_port = a.port
    if a.https_port is not None:
        s.box.https_port = a.https_port
    rt = Runtime(s)
    app = create_app(rt)
    print(f"Pentecost Box {__version__} · profile {s.box.profile} · network mode {s.box.network_mode} · "
          f"console http://127.0.0.1:{s.box.http_port}/console")
    configs = [uvicorn.Config(app, host=s.box.host, port=s.box.http_port, log_level="warning", ws_ping_interval=20)]
    if s.box.https and s.box.https_port:
        try:
            f = rt.ensure_tls()
            host = s.box.https_host or s.box.host
            # lifespan off: the HTTP server already runs startup/shutdown for the shared app
            configs.append(uvicorn.Config(app, host=host, port=s.box.https_port, log_level="warning",
                                          ws_ping_interval=20, lifespan="off",
                                          ssl_certfile=str(f.cert), ssl_keyfile=str(f.key)))
            print(f"HTTPS (Pulpit microphone) on {host}:{s.box.https_port} · CA {f.ca_cert}")
        except Exception as exc:               # HTTPS is optional; HTTP keeps working without it
            logging.getLogger(__name__).error("HTTPS not started: %s", exc)

    async def serve_all() -> None:
        servers = [uvicorn.Server(c) for c in configs]

        async def one(srv, main):
            try:
                await srv.serve()
            except (SystemExit, OSError) as exc:  # e.g. the HTTPS port is taken: keep HTTP running
                if main:
                    raise
                logging.getLogger(__name__).error("HTTPS server stopped: %s", exc)
            finally:
                if main:
                    for other in servers[1:]:
                        other.should_exit = True
        await asyncio.gather(*(one(srv, i == 0) for i, srv in enumerate(servers)))

    asyncio.run(serve_all())
    return 0


def cmd_doctor(a) -> int:
    from .hw import probe
    s = _settings(a)
    r = probe.probe(str(s.data_dir if s.data_dir.exists() else "."))
    est = probe.capacity_estimate(r)
    if a.json:
        print(json.dumps({"report": r.to_dict(), "estimate": est}, indent=2))
        return 0
    print(f"System   {r.os} ({r.arch}), {r.cpu_count} CPU threads, {r.ram_mb // 1024} GB memory, {r.disk_free_gb} GB free")
    print(f"GPU      {', '.join(f'{g.name} {g.mem_total_mb // 1024} GB' for g in r.gpus) or r.jetson or 'none found'}")
    print(f"CUDA     {r.cuda or 'not found'}")
    print(f"Rig      looks like: {r.rig_guess}  ->  about {est['languages_low']}-{est['languages_high']} languages at once (estimate)")
    for w in r.warnings:
        print(f"WARNING  {w}")
    suggestion = {"field": "field-jetson-orin-nano", "value": "value-rtx5060ti-16gb", "high": "high-gx10-128gb",
                  "dev": "dev-rtx4080-windows", "mac": "mac-apple-silicon"}.get(r.rig_guess, "cpu-smoke")
    from .config import PKG_DIR
    if not (PKG_DIR / "profiles" / f"{suggestion}.toml").exists():
        suggestion = "cpu-smoke"                       # the Mac profile ships with the Mac app build
    print(f"Profile  suggested: {suggestion}")
    return 0


def cmd_selftest(a) -> int:
    from .selftest import run
    ok = asyncio.run(run(verbose=True))
    return 0 if ok else 1


def cmd_bench(a) -> int:
    from .agents.bench import run_bench
    from .runtime import Runtime
    s = _settings(a)
    rt = Runtime(s)
    langs = a.langs.split(",") if a.langs else s.languages.enabled
    rep = asyncio.run(run_bench(rt, Path(a.wav), langs, a.minutes))
    print(f"\nLanguages at once on this rig: {rep['languages_at_once']} (report: {rep['file']})")
    return 0


def cmd_bundle(a) -> int:
    from . import bundle as b
    if a.action == "build":
        langs = (a.langs or "es,fa,ar").split(",")
        b.build(a.profile, Path(a.out), langs, Path(a.binaries) if a.binaries else None,
                Path(a.requirements) if a.requirements else None)
    elif a.action == "verify":
        return 1 if b.verify(Path(a.path)) else 0
    elif a.action == "seal":
        pw = getpass.getpass("Passphrase (12+ characters): ")
        if pw != getpass.getpass("Repeat passphrase: "):
            print("Passphrases differ.")
            return 1
        b.seal(Path(a.path), Path(a.out), pw)
    elif a.action == "unseal":
        b.unseal(Path(a.path), Path(a.out), getpass.getpass("Passphrase: "))
    elif a.action == "install":
        s = _settings(a)
        bad = b.verify(Path(a.path))
        if bad and not a.force:
            print("\n".join(bad[:20]))
            print("The bundle is damaged. Copy it again, or use --force to install what is there.")
            return 1
        b.install_payload(Path(a.path), s.install_dir)
        b.import_bibles(s.install_dir, s.bible_db_path)
    return 0


def cmd_bible(a) -> int:
    from .scripture.importers import READERS
    from .scripture.store import BibleInfo, BibleStore
    s = _settings(a)
    if a.action == "list":
        for bi in BibleStore(s.bible_db_path).bibles():
            print(f"{bi.id:10} {bi.lang:8} {bi.verses:6} verses  {bi.name}  [{bi.license}]")
        return 0
    if a.action == "import-all":
        from .bundle import import_bibles
        import_bibles(s.install_dir, s.bible_db_path)
        return 0
    if not (a.license and a.copyright):
        print("Every Bible needs --license and --copyright (shown on each Scripture card).")
        return 1
    store = BibleStore(s.bible_db_path)
    n = store.add_bible(BibleInfo(a.id, a.lang, a.name or a.id, a.id, a.license, a.copyright, str(a.file), "eng", 0),
                        READERS[a.format](Path(a.file)))
    print(f"imported {n} verses into {a.id}")
    return 0 if n else 1


def cmd_licenses(a) -> int:
    from .bundle import artifacts_for, manifest
    prof = a.profile or "value-rtx5060ti-16gb"
    for art in artifacts_for(prof):
        print(f"{art['id']:32} {art.get('redistribute', '?'):6} {art.get('license', '')}")
    for bi in manifest().get("bible", []):
        print(f"bible {bi['id']:26} {'' if bi.get('verified') else '(url unverified) '}{bi['license']}")
    return 0


def cmd_qr(a) -> int:
    import segno
    from .net.qr import listen_url
    s = _settings(a)
    url = listen_url(s.box.http_port, s.box.public_url)
    print(url)
    segno.make(url).terminal(compact=True)
    return 0


def cmd_wipe(a) -> int:
    from .security.vault import Vault
    from .security.wipe import wipe
    s = _settings(a)
    v = Vault(s.data_dir / "vault.json")
    if v.initialized and not v.unlock(getpass.getpass("Admin PIN: ")):
        print("Wrong PIN.")
        return 1
    if input("Type WIPE to confirm: ").strip() != "WIPE":
        return 1
    for line in wipe(s, v, "full" if a.full else "data"):
        print(line)
    return 0


def main(argv=None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    p = argparse.ArgumentParser(prog="pbox", description="Pentecost Box")
    p.add_argument("--version", action="version", version=__version__)
    p.add_argument("--profile", choices=list_profiles())
    p.add_argument("--data-dir")
    sub = p.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("serve"); sp.add_argument("--port", type=int)
    sp.add_argument("--https-port", type=int, help="0 turns HTTPS off"); sp.set_defaults(fn=cmd_serve)
    sp = sub.add_parser("doctor"); sp.add_argument("--json", action="store_true"); sp.set_defaults(fn=cmd_doctor)
    sub.add_parser("selftest").set_defaults(fn=cmd_selftest)
    sp = sub.add_parser("bench"); sp.add_argument("wav"); sp.add_argument("--langs"); sp.add_argument("--minutes", type=float, default=5)
    sp.set_defaults(fn=cmd_bench)
    sp = sub.add_parser("bundle"); sp.add_argument("action", choices=["build", "verify", "seal", "unseal", "install"])
    sp.add_argument("path", nargs="?"); sp.add_argument("--out"); sp.add_argument("--langs"); sp.add_argument("--binaries")
    sp.add_argument("--requirements"); sp.add_argument("--force", action="store_true"); sp.set_defaults(fn=cmd_bundle)
    sp = sub.add_parser("bible"); sp.add_argument("action", choices=["import", "list", "import-all"]); sp.add_argument("file", nargs="?")
    sp.add_argument("--id"); sp.add_argument("--lang"); sp.add_argument("--name"); sp.add_argument("--format", choices=["vpl", "usfm", "reftab"], default="usfm")
    sp.add_argument("--license"); sp.add_argument("--copyright"); sp.set_defaults(fn=cmd_bible)
    sub.add_parser("licenses").set_defaults(fn=cmd_licenses)
    sub.add_parser("qr").set_defaults(fn=cmd_qr)
    sp = sub.add_parser("wipe"); sp.add_argument("--full", action="store_true"); sp.set_defaults(fn=cmd_wipe)
    a = p.parse_args(argv)
    if a.cmd == "bundle" and a.action == "build" and not a.profile:
        p.error("bundle build needs --profile")
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())

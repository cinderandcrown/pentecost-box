"""Supervisor: starts the local model servers, watches their health, restarts them when they fail.

Each server is a child process (llama-server, whisper-server, ...) described in the rig profile.
Restart uses exponential backoff (2, 4, 8 ... 60 s) and gives up loudly after 6 tries in 10 minutes,
so a broken model file shows up as one clear problem instead of an endless crash loop.
Logs go to <data_dir>/logs/<name>.log (memory-only mode sends them to the void).
"""
from __future__ import annotations

import asyncio
import os
import signal
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

import httpx

from ..config import ServerProc, Settings
from ..events import EventBus
from .base import Agent


@dataclass
class ProcState:
    spec: ServerProc
    proc: Optional[asyncio.subprocess.Process] = None
    healthy: bool = False
    starts: List[float] = field(default_factory=list)
    next_try: float = 0.0
    given_up: bool = False
    last_exit: Optional[int] = None
    started_at: float = 0.0


class Supervisor(Agent):
    name = "supervisor"
    title = "Model servers"
    interval_s = 3.0

    def __init__(self, bus: EventBus, s: Settings, probes: Optional[Dict[str, object]] = None):
        super().__init__(bus)
        self.s = s
        self.procs: Dict[str, ProcState] = {p.name: ProcState(p) for p in s.servers.process}
        self.probes = probes or {}          # name -> backend with async health() (when not managed)
        self.client = httpx.AsyncClient(timeout=2.0)
        self.health: Dict[str, bool] = {}

    @property
    def ready(self) -> bool:
        req = [n for n, p in self.procs.items() if p.spec.required] if self.s.servers.manage else []
        ok_procs = all(self.procs[n].healthy for n in req)
        ok_probes = all(self.health.get(n, False) for n in self.probes)
        return ok_procs and ok_probes

    async def setup(self) -> None:
        if self.s.servers.manage:
            for st in self.procs.values():
                await self._spawn(st)

    async def _spawn(self, st: ProcState) -> None:
        cmd = st.spec.cmd
        if not cmd:
            return
        exe = cmd[0]
        if os.sep in exe and not Path(exe).exists():
            st.given_up = True
            self.act(f"cannot start {st.spec.name}", f"program not found: {exe}. Re-run the installer.", "error",
                     server=st.spec.name)
            return
        logdir = self.s.data_dir / "logs"
        if self.s.privacy.memory_only:
            out = asyncio.subprocess.DEVNULL
        else:
            logdir.mkdir(parents=True, exist_ok=True)
            out = open(logdir / f"{st.spec.name}.log", "ab")
        env = dict(os.environ, **st.spec.env)
        try:
            st.proc = await asyncio.create_subprocess_exec(*cmd, cwd=st.spec.cwd or None, env=env,
                                                           stdout=out, stderr=asyncio.subprocess.STDOUT)
        except OSError as exc:
            st.given_up = True
            self.act(f"cannot start {st.spec.name}", str(exc), "error", server=st.spec.name)
            return
        st.starts.append(time.time())
        st.started_at = time.time()
        st.healthy = False
        self.act(f"started {st.spec.name}", "model server launched; waiting for it to load", server=st.spec.name,
                 pid=st.proc.pid)

    async def _probe(self, url: str) -> bool:
        try:
            r = await self.client.get(url)
            return r.status_code == 200
        except httpx.HTTPError:
            return False

    async def step(self) -> None:
        now = time.time()
        for name, st in self.procs.items():
            if not self.s.servers.manage:
                break
            if st.proc and st.proc.returncode is not None:
                st.last_exit = st.proc.returncode
                st.proc = None
                st.healthy = False
                self.act(f"{name} stopped", f"exit code {st.last_exit}", "warn", server=name)
            if st.proc is None and not st.given_up:
                st.starts = [t for t in st.starts if now - t < 600]
                if len(st.starts) >= 6:
                    st.given_up = True
                    self.act(f"gave up restarting {name}",
                             "it crashed 6 times in 10 minutes; check its log or the model file", "error", server=name)
                    continue
                if now >= st.next_try:
                    backoff = min(60, 2 ** max(1, len(st.starts)))
                    st.next_try = now + backoff
                    await self._spawn(st)
                continue
            if st.proc and st.spec.health_url:
                ok = await self._probe(st.spec.health_url)
                if ok != st.healthy:
                    st.healthy = ok
                    self.bus.publish("server.health", server=name, healthy=ok)
                    if ok:
                        self.act(f"{name} ready", f"loaded in {now - st.started_at:.0f}s", server=name)
                if not ok and now - st.started_at > st.spec.startup_timeout_s:
                    self.act(f"restarting {name}", "not answering health checks", "warn", server=name)
                    await self._kill(st)
            elif st.proc:
                st.healthy = True
        for name, backend in self.probes.items():
            try:
                ok = bool(await backend.health())      # type: ignore[attr-defined]
            except Exception:
                ok = False
            if self.health.get(name) != ok:
                self.health[name] = ok
                self.bus.publish("server.health", server=name, healthy=ok)
                if not ok:
                    self.act(f"{name} not reachable", "the model server is down or still loading", "warn",
                             server=name)

    async def _kill(self, st: ProcState) -> None:
        if not st.proc:
            return
        try:
            st.proc.send_signal(signal.SIGTERM if os.name != "nt" else signal.CTRL_BREAK_EVENT)  # type: ignore
        except (ProcessLookupError, ValueError, OSError):
            pass
        try:
            await asyncio.wait_for(st.proc.wait(), 10)
        except asyncio.TimeoutError:
            st.proc.kill()

    async def restart(self, name: str) -> None:
        st = self.procs.get(name)
        if st:
            st.given_up = False
            st.starts.clear()
            await self._kill(st)
            st.next_try = 0

    async def stop(self) -> None:
        await super().stop()
        for st in self.procs.values():
            await self._kill(st)

    def status(self):
        d = super().status()
        d["servers"] = {n: {"healthy": p.healthy, "running": bool(p.proc), "gave_up": p.given_up,
                            "restarts": max(0, len(p.starts) - 1), "last_exit": p.last_exit}
                        for n, p in self.procs.items()}
        d["probes"] = self.health
        d["ready"] = self.ready
        return d

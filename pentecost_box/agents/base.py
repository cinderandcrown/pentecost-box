"""Agent base class.

An agent is a small loop that watches the bus and the system, decides, and acts through the
engine's levers. Agents report every decision as an "agent.action" event with a plain-language
reason, so the pastor console and Forge can always say *why* something changed.

Design rule: real-time control (latency, restarts, load shedding) is deterministic code with
hysteresis. Language models are used where judgment about *language* is needed (quality checks,
summaries, helping the user), never inside the real-time control loop.
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Dict, List, Optional

from ..events import EventBus

log = logging.getLogger(__name__)


class Agent:
    name = "agent"
    title = "Agent"
    interval_s = 2.0

    def __init__(self, bus: EventBus):
        self.bus = bus
        self.task: Optional[asyncio.Task] = None
        self.last_run = 0.0
        self.last_error = ""
        self.actions: List[Dict[str, Any]] = []
        self.state = "idle"

    async def setup(self) -> None:
        pass

    async def step(self) -> None:
        pass

    async def run(self) -> None:
        await self.setup()
        self.state = "running"
        while True:
            try:
                await self.step()
                self.last_error = ""
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # an agent must never take the box down
                log.exception("agent %s failed a step", self.name)
                self.last_error = str(exc)
                self.bus.publish("agent.error", agent=self.name, message=str(exc))
            self.last_run = time.time()
            await asyncio.sleep(self.interval_s)

    def act(self, what: str, why: str, level: str = "info", **data: Any) -> None:
        rec = {"agent": self.name, "what": what, "why": why, "level": level, "ts": time.time(), **data}
        self.actions.append(rec)
        del self.actions[:-100]
        self.bus.publish("agent.action", **rec)

    def start(self) -> None:
        if not self.task:
            self.task = asyncio.create_task(self.run(), name=f"agent-{self.name}")

    async def stop(self) -> None:
        if self.task:
            self.task.cancel()
            try:
                await self.task
            except (asyncio.CancelledError, Exception):
                pass
            self.task = None
        self.state = "stopped"

    def status(self) -> Dict[str, Any]:
        return {"name": self.name, "title": self.title, "state": self.state, "last_error": self.last_error,
                "last_run": self.last_run, "recent": self.actions[-5:]}

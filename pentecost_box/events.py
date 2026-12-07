"""In-process event bus. Every stage and agent talks through it.

Events are plain dicts with a "type" key, so they serialize straight to the console.
Slow subscribers never block the pipeline: when a queue is full the oldest event is dropped
and the drop is counted (the Conductor watches that counter).
"""
from __future__ import annotations

import asyncio
import time
from collections import deque
from typing import Any, Deque, Dict, List, Optional, Set


class Subscription:
    def __init__(self, bus: "EventBus", types: Optional[Set[str]], maxsize: int):
        self.bus = bus
        self.types = types
        self.queue: asyncio.Queue = asyncio.Queue(maxsize=maxsize)
        self.dropped = 0

    def wants(self, ev: Dict[str, Any]) -> bool:
        return self.types is None or ev["type"] in self.types

    def offer(self, ev: Dict[str, Any]) -> None:
        if self.queue.full():
            try:
                self.queue.get_nowait()
                self.dropped += 1
                self.bus.dropped += 1
            except asyncio.QueueEmpty:
                pass
        self.queue.put_nowait(ev)

    async def get(self) -> Dict[str, Any]:
        return await self.queue.get()

    def close(self) -> None:
        self.bus.unsubscribe(self)


class EventBus:
    def __init__(self, history: int = 500):
        self._subs: List[Subscription] = []
        self.history: Deque[Dict[str, Any]] = deque(maxlen=history)
        self.dropped = 0

    def subscribe(self, *types: str, maxsize: int = 1000) -> Subscription:
        sub = Subscription(self, set(types) if types else None, maxsize)
        self._subs.append(sub)
        return sub

    def unsubscribe(self, sub: Subscription) -> None:
        if sub in self._subs:
            self._subs.remove(sub)

    def publish(self, type_: str, **data: Any) -> Dict[str, Any]:
        ev = {"type": type_, "ts": time.time(), **data}
        if not type_.startswith("audio."):
            self.history.append(ev)
        for sub in list(self._subs):
            if sub.wants(ev):
                sub.offer(ev)
        return ev

    def recent(self, *types: str, limit: int = 100) -> List[Dict[str, Any]]:
        out = [e for e in self.history if not types or e["type"] in types]
        return out[-limit:]

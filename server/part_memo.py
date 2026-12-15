"""Process-only successful M12 geometry checks for one application, with fixed expiry."""

from collections import OrderedDict
from threading import Lock
from time import monotonic

from .engine import encoded


class VerifiedModels:
    def __init__(self, version, *, clock=monotonic, limit=32, lifetime=120):
        self.version = version
        self.clock = clock
        self.limit = limit
        self.lifetime = lifetime
        self.lock = Lock()
        self.entries = OrderedDict()
        self.generation = 0

    def _prune(self, now):
        for ref, (deadline, _, _) in list(self.entries.items()):
            if deadline <= now:
                del self.entries[ref]

    def start(self, forget=()):
        """A failure or explicit recompute must also fence out in-flight publishers."""
        with self.lock:
            self._prune(self.clock())
            if forget:
                self.generation += 1
                for ref in forget:
                    self.entries.pop(ref, None)
            return self.generation

    def get(self, ref, identity):
        with self.lock:
            self._prune(self.clock())
            match = self.entries.get(ref)
            if not match or match[1] != identity:
                return None
            self.entries.move_to_end(ref)
            return match[2]

    def publish(self, generation, pending):
        with self.lock:
            now = self.clock()
            self._prune(now)
            if generation != self.generation:
                return
            for ref, (key, value, finished) in pending.items():
                deadline = finished + self.lifetime
                if deadline <= now:
                    continue
                raw = encoded(value)
                if len(raw) > 65536:
                    continue
                self.entries[ref] = (deadline, key, raw)
                self.entries.move_to_end(ref)
                if len(self.entries) > self.limit:
                    self.entries.popitem(last=False)

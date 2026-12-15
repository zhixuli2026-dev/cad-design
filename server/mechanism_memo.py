"""Small, per-workbench cache of immutable checked M12 preview data. Never stores STEP files."""

import json
from collections import OrderedDict
from threading import Lock
from time import monotonic

from .engine import digest, encoded
from .projects import Conflict


class Memo:
    def __init__(self, version, *, clock=monotonic, ttl=300, limit=24, capacity=24 * 1024**2):
        self.version = version
        self.clock = clock
        self.ttl = ttl
        self.limit = limit
        self.capacity = capacity
        self.lock = Lock()
        self.entries = OrderedDict()
        self.tickets = OrderedDict()

    def _prune(self, now):
        for key, (deadline, _, _) in list(self.entries.items()):
            if deadline <= now:
                del self.entries[key]

    def _clear(self, scope):
        self.tickets.pop(scope, None)
        for key in list(self.entries):
            if key[0] == scope:
                del self.entries[key]

    def begin(self, scope, fresh):
        with self.lock:
            self._prune(self.clock())
            if fresh:
                self._clear(scope)
            token = self.tickets.setdefault(scope, object())
            self.tickets.move_to_end(scope)
            while len(self.tickets) > self.limit:
                self._clear(next(iter(self.tickets)))
            return token

    def _valid(self, scope, ticket):
        if self.tickets.get(scope) is not ticket:
            raise Conflict("同一评审已重新核对，请取回最新结果")

    def get(self, scope, ticket, key):
        with self.lock:
            self._valid(scope, ticket)
            self._prune(self.clock())
            ref = (scope, key)
            if ref not in self.entries:
                return None
            _, sha, raw = self.entries[ref]
            if digest(raw) != sha:
                self._clear(scope)
                raise Conflict("临时结果已失效，请重新核对")
            self.entries.move_to_end(ref)
        return json.loads(raw)

    def publish(self, scope, ticket, pending):
        # Encode before taking the lock. Only a completed pair can publish new entries.
        items = []
        for key, (when, value) in pending.items():
            raw = encoded(value)
            if len(raw) <= self.capacity:
                items.append((key, (when + self.ttl, digest(raw), raw)))
        with self.lock:
            self._valid(scope, ticket)
            now = self.clock()
            self._prune(now)
            for key, item in items:
                if item[0] <= now:
                    continue
                ref = (scope, key)
                self.entries[ref] = item
                self.entries.move_to_end(ref)
            size = sum(len(blob) for _, _, blob in self.entries.values())
            while len(self.entries) > self.limit or size > self.capacity:
                _, (_, _, removed) = self.entries.popitem(last=False)
                size -= len(removed)

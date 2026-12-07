"""Offline-only protocol model; not a HID writer or an integration adapter.

Boolean inputs represent separately implemented, fail-closed observations. In
particular, `same_description` must compare open file descriptions, not stat
fields. Nothing here opens a device or makes the observations real.
"""

from dataclasses import dataclass
import math


@dataclass
class Watcher:
    failed: bool = False

    def observe(self, read) -> bool:
        """Translate a failed poll, ownership, or graph observation to fault."""
        try:
            return self.sample(**read())
        except Exception:
            self.failed = True
            return False

    def sample(self, *, poll_mask: int, bad_mask: int, same_description: bool,
               anchor_owned: bool, child_owned: bool, identity: bool,
               graph: bool, writer_alive: bool) -> bool:
        # False and uncertain values are both terminal. Never resurrect a
        # session when a path reappears or a later sample happens to succeed.
        if (not isinstance(poll_mask, int) or poll_mask < 0
                or not isinstance(bad_mask, int) or bad_mask <= 0
                or poll_mask & bad_mask or any(v is not True for v in
                (same_description, anchor_owned, child_owned, identity,
                 graph, writer_alive))):
            self.failed = True
        return not self.failed


@dataclass
class Writer:
    """Models a writer that needs a short-lived supervisor permit per write.

    This is only a model: a production writer must enforce it itself and use
    a monotonic clock, protected IPC, bounded work and shutdown independently.
    """
    deadline: float = 0.0
    granted: bool = False
    failed: bool = False
    writes: int = 0

    def permit(self, now: float, duration: float, watcher_ok: bool) -> None:
        if (self.failed or watcher_ok is not True or not math.isfinite(now)
                or (self.granted and now >= self.deadline)
                or not math.isfinite(duration) or not 0 < duration <= 0.5):
            self.failed = True
        else:
            self.deadline = now + duration
            self.granted = True

    def write(self, now: float, *, full_write: bool) -> bool:
        if (self.failed or not self.granted or not math.isfinite(now) or now >= self.deadline
                or full_write is not True):
            self.failed = True
            return False
        self.writes += 1
        return True

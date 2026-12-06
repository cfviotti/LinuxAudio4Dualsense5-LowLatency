"""Retain actual sender windows and operator markers on one host clock."""

from collections import deque
import secrets
from threading import Lock
import time

from sender_state import packet_snapshot


WINDOW_MS = 60_000
MAX_ROWS = 600
FIELDS = ("sample_ms", "stream", "window_ms", "window_sent", "max_gap_us", "max_write_us",
          "late_gaps", "counter", "sent", "failed", "queue_full", "fe", "codec_applied",
          "block_requested", "block_observed", "headset_report_id", "sample_period_ms", "reprime_resumed")


class PacketTrace:
    def __init__(self, playback):
        self.playback = playback
        self.lock = Lock()
        self.rows = deque(maxlen=MAX_ROWS)
        self.generation = secrets.token_hex(8)
        self.cursor = 0
        self.last_sample = None

    def _append(self, row):
        self.cursor += 1
        self.rows.append({"id": self.cursor, **row})

    def mark(self):
        stamp = time.monotonic_ns() // 1_000_000
        date = time.time_ns() // 1_000_000
        with self.lock:
            self._append({"kind": "heard_cut", "sample_ms": stamp, "wall_ms": date})
        return {"timestamp_ms": date}

    def read(self, after=None):
        now = time.monotonic_ns() // 1_000_000
        with self.lock:
            latest = self.last_sample
            reset = (after is None or after > self.cursor or bool(self.rows and after < self.rows[0]["id"] - 1))
            rows = [row for row in self.rows if now - WINDOW_MS <= row["sample_ms"] <= now
                    and (reset or row["id"] > after)]
            return {"generation": self.generation, "cursor": self.cursor, "reset": reset,
                    "now_ms": now, "window_ms": WINDOW_MS, "rows": rows, "latest": latest,
                    "fresh": latest is not None and 0 <= now - latest["sample_ms"] <= 2500}

    def run(self):
        while not self.playback.stop.is_set():
            with self.playback.lock:
                active = self.playback.info["running"] is not None
            if active:
                packet = packet_snapshot(self.playback.stats)
                stamp, stream = packet.get("sample_ms"), packet.get("stream")
                now = time.monotonic_ns() // 1_000_000
                if type(stream) is int and type(stamp) is int and 0 <= now - stamp <= 2500:
                    observed = {key: packet[key] for key in FIELDS if type(packet.get(key)) is int}
                    with self.lock:
                        previous = self.last_sample
                        if previous is None or stamp > previous["sample_ms"]:
                            self.last_sample = observed
                            self._append({"kind": "sender", **observed})
            self.playback.stop.wait(.05 if active else .25)

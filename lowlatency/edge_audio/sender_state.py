"""Atomic sender control files and the qualified first-playback re-prime."""

import json
from pathlib import Path
import tempfile
import time

def atomic_write(path, value):
    encoded = value if isinstance(value, bytes) else value.encode('ascii')
    with tempfile.NamedTemporaryFile(mode='wb', dir=path.parent, delete=False) as output:
        pending = Path(output.name)
        try:
            output.write(encoded)
            output.close()
            pending.replace(path)
        finally:
            pending.unlink(missing_ok=True)


def packet_snapshot(path):
    try:
        packet = json.loads(path.read_text(encoding='ascii'))
    except (OSError, ValueError):
        return {}
    return packet if isinstance(packet, dict) else {}


class StartupPrime:
    """Issue one re-prime per new matching sender, once audio has reached it."""

    def __init__(self, stats, command, spec):
        self.spec = spec
        self.match = {'fe': self.spec['fe'], 'codec_applied': self.spec.get('codec_applied', 1),
                      'phase_pacing': self.spec.get('phase_pacing', 1),
                      'phase_margin_us': self.spec.get('phase_margin_us', 400),
                      'reprime_available': 1}
        if self.spec['report'] != 0x36:
            self.match['headset_report_id'] = self.spec['report']
        self.stats = stats
        self.command = command
        self.old_stream = packet_snapshot(stats).get('stream')
        self.started = time.monotonic_ns() // 1_000_000
        self.expected = None
        self.done = False
        self.status = 'waiting_for_telemetry'

    def poll(self):
        if self.done:
            return
        packet = packet_snapshot(self.stats)
        if any(type(packet.get(field)) is not int for field in
               ('sample_ms', 'stream', 'sent', 'reprime_requested', 'reprime_started', 'reprime_resumed')):
            self.status = 'waiting_for_telemetry'
            return
        now = time.monotonic_ns()
        if not (self.started <= packet['sample_ms'] <= now // 1_000_000
                and now // 1_000_000 - packet['sample_ms'] <= 2000
                and packet['stream'] != self.old_stream):
            self.status = 'waiting_for_telemetry'
            return
        if packet['sent'] <= 0:
            self.status = 'waiting_for_audio'
            return
        if (packet.get('block_observed') != self.spec['frames']
                or packet.get('block_requested') != self.spec['frames']):
            self.status = 'callback_mismatch'
            return
        if (any(packet.get(field) != value for field, value in self.match.items())
                or packet.get('reprime_quiet_ms') != self.spec.get('reprime_quiet_ms')
                or packet.get('headset_report_id', self.spec['report']) != self.spec['report']):
            self.status = 'waiting_for_profile'
            return
        self.status = 'waiting_for_acknowledgment'
        if self.expected is None:
            if not packet['reprime_requested'] == packet['reprime_started'] == packet['reprime_resumed']:
                return
            generation = packet['reprime_requested'] + 1
            atomic_write(self.command, f"{now} {self.spec['fe']}\n")
            self.expected = packet['stream'], generation
        elif (packet['stream'], packet['reprime_requested']) == self.expected and (
                packet['reprime_requested'] == packet['reprime_started'] == packet['reprime_resumed']):
            self.done = True
            self.status = 'confirmed'
            print('Gameplay sender and startup re-prime confirmed', flush=True)

"""One continuous native stereo source, FL→Deck FL and FR→Edge FL.

Its two channels are exactly the byte-for-byte interleaved PCM produced by the
original relative harness. It owns no sink selection, service, or global clock.
"""

from collections import deque
import json
import os
from pathlib import Path
import selectors
import signal
import subprocess
import time


from graph import active_samples, command, driver_id, graph, node, wait_for, stop


FEEDER = Path(__file__).resolve().parents[1] / 'bin' / 'continuous-probe'
RATE = 48000
MAX_FRAMES = 1000000


def port(rows, name, direction, channel):
    owner = node(rows, name)
    if not owner:
        return None
    matches = [row['id'] for row in rows if row['type'] == 'PipeWire:Interface:Port'
               and (props := row['info']['props']).get('node.id') == owner['id']
               and props.get('port.direction') == direction
               and props.get('port.name', '').endswith(channel)]
    return matches[0] if len(matches) == 1 else None


def source_links(rows, name):
    owner = node(rows, name)
    if not owner:
        return set()
    source_ports = {row['id'] for row in rows if row['type'] == 'PipeWire:Interface:Port'
                    and row['info']['props'].get('node.id') == owner['id']
                    and row['info']['props'].get('port.direction') == 'out'}
    return {(row['info']['output-port-id'], row['info']['input-port-id'])
            for row in rows if row['type'] == 'PipeWire:Interface:Link'
            and row['info']['state'] == 'active'
            and row['info']['output-port-id'] in source_ports}


def other_playback(rows, probe, wired, edge):
    """Count other application streams linked to each measured sink."""
    streams = {row['id'] for row in rows if row['type'] == 'PipeWire:Interface:Node'
               and row['id'] != probe
               and row['info']['props'].get('media.class') == 'Stream/Output/Audio'}
    branches = {wired: set(), edge: set()}
    for row in rows:
        if row['type'] != 'PipeWire:Interface:Link':
            continue
        info = row['info']
        source, target = info.get('output-node-id'), info.get('input-node-id')
        if info.get('state') == 'active' and source in streams and target in branches:
            branches[target].add(source)
    return {'deck': len(branches[wired]), 'edge': len(branches[edge])}


class ProbeSource:
    """`with ProbeSource(pcm, ...) as e: base=e.arm()`.

    `e.releases(phase_frame)` yields recent queue-time estimates for every
    source period containing that exact phase. This is source scheduling, not
    delivery or DAC timing. `e.telemetry` retains the raw bounded scalar log.
    """

    def __init__(self, pcm, *, cancel, output, wired_sink, edge_sink,
                 repeat=True, expected_frames=None, graph_check=None):
        if not isinstance(pcm, bytes) or not pcm or len(pcm) % 4 or len(pcm) // 4 > MAX_FRAMES:
            raise ValueError('Choose complete interleaved 48-kHz S16 stereo PCM <= 1M frames.')
        if expected_frames not in (None, 256, 512):
            raise ValueError('Expected source callback must be 256, 512, or auto.')
        self.pcm = pcm
        self.period_frames = len(pcm) // 4
        self.cancel = cancel
        self.output = Path(output)
        self.wired_sink = wired_sink
        self.edge_sink = edge_sink
        self.repeat = repeat
        self.expected_frames = expected_frames
        self.graph_check = graph_check
        self.proc = None
        self.name = None
        self.base_ns = None
        self._armed = False
        self._reader = None
        self._pending = b''
        self.rows = deque(maxlen=4096)
        self.last_end = None
        self.cycle_limits = None
        self.telemetry = None
        self.pcm_file = None

    def _graph(self):
        rows = graph()
        player = node(rows, self.name)
        wired = node(rows, self.wired_sink)
        edge = node(rows, self.edge_sink)
        if not all((player, wired, edge)):
            raise RuntimeError('The exact continuous source or target sink disappeared.')
        expected = {(port(rows, self.name, 'out', 'FL'), port(rows, self.wired_sink, 'in', 'FL')),
                    (port(rows, self.name, 'out', 'FR'), port(rows, self.edge_sink, 'in', 'FL'))}
        if any(None in pair for pair in expected) or source_links(rows, self.name) != expected:
            raise RuntimeError('The continuous stereo source lost an exact FL/FR route.')
        if self.graph_check is not None:
            self.graph_check(rows)
        return rows, (player['id'], wired['id'], edge['id'])

    def check_links(self):
        """Original Harness-compatible exact owned-route check.

        Other applications may open or close links during gameplay; only this
        source's two FL/FR output links are constrained.
        """
        rows, identities = self._graph()
        if self.proc is None or self.proc.poll() is not None:
            raise RuntimeError('The native continuous source is not running.')
        return other_playback(rows, *identities)

    def _geometry(self):
        rows, _ = self._graph()
        ident = driver_id(node(rows, self.name))
        if not ident:
            return False
        samples = list(active_samples(command('pw-top', '-b', '-n', '4')))
        observed = [(q, rate) for driver, q, rate in samples if driver == ident][-2:]
        return len(observed) == 2 and all(
            q > 0 and rate == RATE and
            (self.expected_frames is None or q == self.expected_frames) for q, rate in observed)

    def _geometry_ready(self):
        try:
            return self._geometry()
        except RuntimeError:
            return False

    def __enter__(self):
        if self.cancel.is_set():
            raise InterruptedError('Continuous source setup cancelled.')
        if not self.output.is_dir() or self.output.is_symlink():
            raise RuntimeError('Choose a private output directory.')
        if self.output.stat().st_uid != os.getuid() or self.output.stat().st_mode & 0o077:
            raise RuntimeError('The continuous output directory must be private and user-owned.')
        self.pcm_file = self.output / 'source.pcm'
        self.telemetry = self.output / 'source-callbacks.jsonl'
        if any(path.exists() or path.is_symlink() for path in (self.pcm_file, self.telemetry)):
            raise RuntimeError('The continuous source files already exist.')
        self.name = 'continuous' + os.urandom(5).hex()
        if not self.wired_sink or not self.edge_sink or self.wired_sink == self.edge_sink:
            raise RuntimeError('Two different exact output sinks are required.')
        first = graph()
        if not node(first, self.wired_sink) or not node(first, self.edge_sink):
            raise RuntimeError('The exact wired and Edge sinks are missing.')
        try:
            fd = os.open(self.pcm_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, 'wb', buffering=0) as file:
                file.write(self.pcm)
            self.proc = subprocess.Popen([str(FEEDER), self.name, str(self.pcm_file),
                                          str(self.telemetry), 'loop' if self.repeat else 'once',
                                          str(self.expected_frames or 512)], stdout=subprocess.PIPE,
                                         stderr=subprocess.DEVNULL, bufsize=0)
            for source_channel, sink in (('FL', self.wired_sink), ('FR', self.edge_sink)):
                start = wait_for(lambda: port(graph(), self.name, 'out', source_channel))
                end = wait_for(lambda: port(graph(), sink, 'in', 'FL'))
                subprocess.run(['pw-link', '-w', str(start), str(end)], check=True, timeout=6)
            wait_for(self._geometry_ready, seconds=6)
            if self.proc.poll() is not None:
                raise RuntimeError('The continuous native source exited before arm.')
            self._reader = self.telemetry.open('rb', buffering=0)
            return self
        except BaseException:
            self._cleanup()
            raise

    def arm(self):
        if self.proc is None or self.proc.poll() is not None or self._armed:
            raise RuntimeError('The continuous source is unavailable or already armed.')
        self._graph()
        if self.cancel.is_set():
            raise InterruptedError('Continuous source arm cancelled.')
        self._armed = True
        self.proc.send_signal(signal.SIGUSR1)
        selector = selectors.DefaultSelector()
        try:
            selector.register(self.proc.stdout, selectors.EVENT_READ)
            deadline = time.monotonic() + 1
            data = b''
            while time.monotonic() < deadline and b'\n' not in data:
                if self.cancel.is_set():
                    raise InterruptedError('Continuous source arm cancelled.')
                if selector.select(min(.05, max(0, deadline - time.monotonic()))):
                    part = os.read(self.proc.stdout.fileno(), 128)
                    if not part:
                        break
                    data += part
                    if len(data) > 64:
                        break
            if not data.startswith(b'base_ns=') or data.count(b'\n') != 1 or not data.endswith(b'\n'):
                raise RuntimeError('No unique common source release arrived promptly.')
            raw = data[8:-1]
            if not raw.isdigit() or len(raw) > 20 or int(raw) <= 0:
                raise RuntimeError('Malformed common source release.')
            self.base_ns = int(raw)
            return self.base_ns
        finally:
            selector.close()

    def _poll_rows(self):
        if self._reader is None:
            return
        data = self._pending + (self._reader.read() or b'')
        lines = data.split(b'\n')
        self._pending = lines.pop()
        if len(self._pending) > 4096:
            raise RuntimeError('Continuous callback telemetry has an oversized partial row.')
        for line in lines:
            if len(line) > 4096:
                raise RuntimeError('Continuous callback telemetry has an oversized row.')
            item = json.loads(line)
            if (set(item) != {'first_frame', 'active_frames', 'before_ns', 'after_ns',
                             'cycle_frames', 'chunk_frames'} or
                    any(type(value) is not int or value < 0 for value in item.values()) or
                    not 0 < item['active_frames'] <= item['chunk_frames'] or
                    not 0 < item['before_ns'] <= item['after_ns'] or
                    (self.expected_frames is not None and
                     (item['cycle_frames'] != self.expected_frames or
                      item['chunk_frames'] != self.expected_frames)) or
                    (self.last_end is not None and item['first_frame'] != self.last_end)):
                raise RuntimeError('The native continuous source callback timeline is invalid.')
            self.last_end = item['first_frame'] + item['active_frames']
            self.rows.append(item)
            cycle = item['cycle_frames']
            if cycle > 0:
                low, high = self.cycle_limits or (cycle, cycle)
                self.cycle_limits = min(low, cycle), max(high, cycle)

    def observed_geometry(self):
        self._poll_rows()
        if not self.rows:
            return None
        latest = self.rows[-1]
        low, high = self.cycle_limits or (None, None)
        return {'preferred_frames': self.expected_frames or 512,
                'latest_cycle_frames': latest['cycle_frames'] or None,
                'latest_chunk_frames': latest['chunk_frames'],
                'min_cycle_frames': low, 'max_cycle_frames': high}

    def releases(self, phase_frame):
        """Recent estimated queue times for this exact source-period phase.

        The first frame's origin is the midpoint of queue-before/after, then
        the exact frame offset is projected at 48 kHz. This is a source-clock
        estimate within a queued block, not measured radio or DAC delivery.
        """
        if type(phase_frame) is not int or not 0 <= phase_frame < self.period_frames:
            raise ValueError('phase_frame must be inside the exact source period.')
        self._poll_rows()
        results = []
        for row in self.rows:
            if row['cycle_frames'] == 0:
                continue
            first, end = row['first_frame'], row['first_frame'] + row['active_frames']
            target = first // self.period_frames * self.period_frames + phase_frame
            if target < first:
                target += self.period_frames
            if target < end:
                results.append((row['before_ns'] + row['after_ns']) // 2 +
                               round((target - first) * 1_000_000_000 / RATE))
        return tuple(results)

    def _cleanup(self):
        try:
            stop(self.proc)
            if self.name is not None:
                wait_for(lambda: not node(graph(), self.name))
        finally:
            if self._reader is not None:
                self._reader.close()
                self._reader = None
            if self.proc is not None and self.proc.stdout is not None:
                self.proc.stdout.close()

    def __exit__(self, exc_type, exc, tb):
        try:
            if exc_type is None and not self.cancel.is_set():
                self._poll_rows()
                if not self.rows:
                    raise RuntimeError('No timed native callback was observed.')
        finally:
            self._cleanup()
        return False

"""Private disposable PipeWire graph with a socket-backed fake HID writer."""
import json
import os
from pathlib import Path
import socket
import subprocess
import threading
import time

runtime = Path(os.environ['XDG_RUNTIME_DIR'])
processes = []
done = threading.Event()
server = socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET)
server.bind(str(runtime / 'fakehid.sock')); server.listen(4); server.settimeout(.2)
reports = []

def receive():
    while not done.is_set():
        try: connection, _ = server.accept()
        except TimeoutError: continue
        except OSError:
            if done.is_set(): return
            raise
        connection.settimeout(.2)
        with connection:
            while not done.is_set():
                try: report = connection.recv(1024)
                except TimeoutError: continue
                if not report: break
                reports.append((len(report), report[0]))

thread = threading.Thread(target=receive, daemon=True); thread.start()

def start(argv, env=None):
    p = subprocess.Popen(argv, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    processes.append(p); return p

def lookup(name):
    p = subprocess.run(['pw-dump'], capture_output=True)
    if p.returncode: return []
    return [x['info']['props'] for x in json.loads(p.stdout)
            if x.get('type') == 'PipeWire:Interface:Node'
            and x.get('info', {}).get('props', {}).get('node.name') == name]

def wait(predicate, label):
    end = time.monotonic() + 8
    while time.monotonic() < end:
        result = predicate()
        if result: return result
        time.sleep(.05)
    failures = [(p.args, p.returncode, p.stderr.read().decode(errors='replace'))
                for p in processes if p.poll() is not None]
    raise RuntimeError(f'timeout {label}; exited={failures}')

try:
    start(['pipewire'])
    wait(lambda: (runtime / 'pipewire-0').exists(), 'private server')
    start(['wireplumber'])
    (runtime / 'preset').write_text('24\n')
    (runtime / 'tuning').write_text('92 0 125 512 1\n')
    env = dict(os.environ, LD_PRELOAD=str(runtime / 'shim.so'),
        EDGE_PRIVATE_HID_SOCKET=str(runtime / 'fakehid.sock'),
        EDGE_RESEARCH_CONTROL_SLOT='24', EDGE_RESEARCH_PRESET_FILE=str(runtime / 'preset'),
        EDGE_AUDIO_TUNING_FILE=str(runtime / 'tuning'), EDGE_PACKET_STATS_FILE=str(runtime / 'stats'),
        EDGE_AUDIO_REPRIME_FILE=str(runtime / 'reprime'), EDGE_AUDIO_HEADSET_REPORT='neo35',
        EDGE_AUDIO_NEO34_TRIAL='1', EDGE_AUDIO_NEO34_SHORT='1', EDGE_AUDIO_NEO34_NEARBY_FE='1',
        EDGE_AUDIO_PHASE_PACING_US='400', EDGE_AUDIO_PREFIX8_WORKER_LOWER='1',
        EDGE_AUDIO_PREFIX8_NEIGHBOR_TRIAL='1', EDGE_AUDIO_COMPACT_PREFIX8='32',
        EDGE_AUDIO_WORKER_POLL_US='250', LINUXAUDIO_EXPERIMENT_CHUNK_DIAG='1')
    observed = []
    for binary, expected in (('original', 'DualSense BT Speaker'), ('candidate', 'Edge Headphones (BT)')):
        child = start([str(runtime / binary), '--audio-only-research', '--device', '/dev/hidraw199',
            '--controller-address', '00:11:22:33:44:55', '--headphone-volume', '92', '--volume-only-state'], env)
        node = wait(lambda: (items[0] if len(items := lookup('ds5_edge_research_only')) == 1 else None), binary)
        assert node.get('node.description') == expected, node
        assert node.get('media.class') == 'Audio/Sink', node
        observed.append({k: node.get(k) for k in ('node.name', 'node.description', 'media.name', 'media.class')})
        child.terminate(); child.wait(timeout=5)
        wait(lambda: not lookup('ds5_edge_research_only'), 'node removal')
    assert observed[0]['node.name'] == observed[1]['node.name'] == 'ds5_edge_research_only'
    assert len(reports) >= 2, reports
    print('PASS fake-HID actual sender graph:', json.dumps(observed), 'report shapes:', sorted(set(reports)))
finally:
    done.set(); server.close()
    for child in reversed(processes):
        if child.poll() is None: child.terminate()
    for child in reversed(processes):
        try: child.wait(timeout=3)
        except subprocess.TimeoutExpired: child.kill(); child.wait(timeout=3)
    thread.join(timeout=2)

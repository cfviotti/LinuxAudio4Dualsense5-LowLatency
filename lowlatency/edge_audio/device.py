"""Bluetooth Edge discovery and bounded child-process cleanup."""

from dataclasses import dataclass
from functools import lru_cache
import json
import os
from pathlib import Path
import re
import subprocess
import time

HID_ID = '0005:0000054c:00000df2'
MAC = re.compile(r'(?:[0-9a-f]{2}:){5}[0-9a-f]{2}\Z')
BLUEZ_DEVICE = re.compile(r'(/org/bluez/hci[0-9]+)/dev_((?:[0-9A-F]{2}_){5}[0-9A-F]{2})(?=\s|$)')
SENDER_INSTANCE = 'edge.lowlatency.instance'
MIC_SOURCE = 'ds5_edge_mic_lab'
MIC_DESCRIPTION = 'DualSense Edge microphone (BT lab)'
Controller = tuple[str, str, str]


class CleanupUnconfirmed(RuntimeError):
    """An owned sender could not be reaped."""


@dataclass(frozen=True)
class ControllerDiscovery:
    connected: tuple[Controller, ...] = ()
    disconnected: frozenset[Controller] = frozenset()
    unverified: frozenset[tuple[str, str, str | None]] = frozenset()
    enumerated: bool = False


def command(argv, timeout=4):
    return subprocess.run(argv, capture_output=True, text=True, timeout=timeout, check=True).stdout.strip()


def bluez_connected(adapter, address):
    """Read adapter ownership and connection state from the same reply."""
    path = adapter + '/dev_' + address.upper().replace(':', '_')
    args = ['busctl', '--system', '--json=short', 'call', 'org.bluez', path,
            'org.freedesktop.DBus.Properties', 'GetAll', 's', 'org.bluez.Device1']
    try:
        reply = json.loads(command(args))
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    if not isinstance(reply, dict) or reply.get('type') != 'a{sv}':
        return None
    values = reply.get('data')
    if not isinstance(values, list) or len(values) != 1 or not isinstance(values[0], dict):
        return None
    owner = values[0].get('Adapter')
    status = values[0].get('Connected')
    if (owner != {'type': 'o', 'data': adapter} or not isinstance(status, dict)
            or status.get('type') != 'b' or type(status.get('data')) is not bool):
        return None
    return status['data']


def connected_devices(sysroot=Path('/sys/class/hidraw')):
    """Return verified connections and any devices whose status was unavailable."""
    try:
        nodes = [node for node in sysroot.iterdir() if node.name.startswith('hidraw')]
    except FileNotFoundError:
        nodes = []
    except OSError:
        return ControllerDiscovery()

    edges = []
    enumerated = True
    for node in nodes:
        try:
            uevent = (node / 'device/uevent').read_text()
        except FileNotFoundError:
            continue
        except (OSError, ValueError):
            enumerated = False
            continue
        fields = dict(line.split('=', 1) for line in uevent.splitlines() if '=' in line)
        address = fields.get('HID_UNIQ', '').lower()
        if fields.get('HID_ID', '').lower() == HID_ID and MAC.fullmatch(address):
            edges.append((node.name, address))
    if not edges:
        return ControllerDiscovery(enumerated=enumerated)
    try:
        tree = command(['busctl', '--system', 'tree', 'org.bluez'])
    except (OSError, subprocess.SubprocessError):
        return ControllerDiscovery(unverified=frozenset((node, address, None) for node, address in edges))
    adapters_by_address = {}
    for adapter, device in BLUEZ_DEVICE.findall(tree):
        address = device.lower().replace('_', ':')
        adapters_by_address.setdefault(address, set()).add(adapter)
    found = []
    disconnected = set()
    unverified = set()
    for node, address in edges:
        adapters = adapters_by_address.get(address)
        if not adapters:
            # The kernel still has this Edge, but BlueZ did not list its adapter.
            unverified.add((node, address, None))
            continue
        for adapter in adapters:
            controller = (node, address, adapter)
            status = bluez_connected(adapter, address)
            if status is True:
                found.append(controller)
            elif status is False:
                disconnected.add(controller)
            else:
                unverified.add(controller)
    return ControllerDiscovery(connected=tuple(found), disconnected=frozenset(disconnected),
                               unverified=frozenset(unverified), enumerated=enumerated)


def sinks():
    lines = command(['pactl', 'list', 'short', 'sinks']).splitlines()
    return {row.split('\t')[1] for row in lines if len(row.split('\t')) > 1}


def audio_nodes(kind):
    try:
        rows = json.loads(command(['pactl', '-f', 'json', 'list', kind], timeout=1))
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        return None
    return rows


@lru_cache(maxsize=1)
def sink_descriptions(refresh_slot):
    """Share a short-lived description lookup across panel polling requests."""
    return {row['name']: row['description'].strip()
            for row in (audio_nodes('sinks') or [])
            if isinstance(row.get('name'), str)
            and isinstance(row.get('description'), str) and row['description'].strip()}


def sink_description(name):
    return sink_descriptions(int(time.monotonic()) // 2).get(name) if name else None


def audio_node_status(kind, name, instance, media_class=None):
    """Check the Pulse-visible graph for one node owned by this sender."""
    rows = audio_nodes(kind)
    if rows is None:
        return None
    matching = [row for row in rows if row.get('name') == name]
    if len(matching) != 1:
        return False
    properties = matching[0].get('properties')
    if not isinstance(properties, dict):
        return None
    if media_class is not None:
        if 'media.class' not in properties or SENDER_INSTANCE not in properties:
            return None
        if properties['media.class'] != media_class:
            return False
    return properties.get(SENDER_INSTANCE) == instance


def sink_status(name, instance):
    return audio_node_status('sinks', name, instance)


def microphone_status(instance):
    available = audio_node_status('sources', MIC_SOURCE, instance, 'Audio/Source')
    selected = None
    if available:
        try:
            source = command(['pactl', 'get-default-source'], timeout=1)
            selected = source == MIC_SOURCE if source else None
        except (OSError, subprocess.SubprocessError):
            pass
    return {'description': MIC_DESCRIPTION, 'available': available, 'default': selected}


def known_competing_writer():
    """Best-effort check; not an exclusive lock against arbitrary HID writers."""
    for process in Path('/proc').iterdir():
        if not process.name.isdigit() or int(process.name) == os.getpid():
            continue
        try:
            comm = (process/'comm').read_text().strip()
            executable = os.readlink(process/'exe')
            if ((comm in ('dualsense-neo', 'linuxaudio', 'ds5_membrane_si')
                     or Path(executable).name == 'ds5_membrane_sink'
                     or 'edge-audio-local' in Path(executable).parts) or
                    ('/.scratch/linuxaudio-' in executable and
                     Path(executable).name in ('research', 'fe-enabled'))):
                return True
        except OSError:
            pass
    return False


def stop_child(child):
    try:
        if child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=8)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(timeout=3)
    except (OSError, subprocess.SubprocessError) as exc:
        raise CleanupUnconfirmed('backend termination could not be confirmed') from exc
    return child.returncode

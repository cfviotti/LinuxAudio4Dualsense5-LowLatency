"""Read Classic page scan and optionally lease the reviewed Steam Deck hold."""

from configparser import ConfigParser, Error as ConfigError
from dataclasses import dataclass, replace
import fcntl
from hashlib import sha256
from pathlib import Path
import re
import stat
import subprocess
from threading import Lock
import time

from device import command


HELPER = Path('/etc/edge-audio-scan-hold')
HELPER_HASH = '9b53cda83e8809e43eae3af187ee627dd4480675833dbcef6e9f4ef76a3b2d08'
UNIT = 'edge-classic-page-scan-hold.service'
TRIAL = 'edge-fast-connectable-trial.service'
LEASE_SECONDS = 520
FAILURES = (OSError, RuntimeError, ValueError, ConfigError, subprocess.SubprocessError)


@dataclass(frozen=True)
class Radio:
    adapter: Path
    page_scan: bool
    inquiry_scan: bool


def physical_scan():
    info = command(['/usr/bin/hciconfig', 'hci0'], timeout=2)
    flags = next((set(line.split()) for line in info.splitlines() if line.lstrip().startswith('UP ')), set())
    if 'Bus: UART' not in info or not {'UP', 'RUNNING'} <= flags:
        raise RuntimeError('The built-in UART Bluetooth adapter is unavailable.')
    return Radio(Path('/sys/class/bluetooth/hci0').resolve(strict=True), 'PSCAN' in flags, 'ISCAN' in flags)


def management_settings():
    info = command(['/usr/bin/btmgmt', '-i', 'hci0', 'info'], timeout=2)
    match = re.search(r'^\s*current settings:(.+)$', info, re.M)
    if not match:
        raise RuntimeError('Bluetooth management settings could not be read.')
    return frozenset(match[1].split())


def saved_policy():
    contents = Path('/etc/bluetooth/main.conf').read_bytes()
    config = ConfigParser(interpolation=None, strict=False)
    config.read_string(contents.decode())
    params = command(['/usr/bin/hciconfig', 'hci0', 'pageparms'], timeout=2)
    slots = re.search(r'Page interval:\s+(\d+) slots.*window:\s+(\d+) slots', params)
    if config.getboolean('General', 'FastConnectable', fallback=False) or not slots or slots.groups() != ('2048', '18'):
        raise RuntimeError('The standard 2048/18-slot scan policy is required.')
    return sha256(contents).digest()


def idle(unit):
    args = ['/usr/bin/systemctl', 'show', '-p', 'ActiveState', '--value', unit]
    return command(args, timeout=2) in ('inactive', 'failed')


def helper_present():
    try:
        info = HELPER.lstat()
        return (stat.S_ISREG(info.st_mode) and (info.st_uid, info.st_gid) == (0, 0)
                and stat.S_IMODE(info.st_mode) == 0o755 and info.st_size < 4096
                and sha256(HELPER.read_bytes()).hexdigest() == HELPER_HASH)
    except OSError:
        return False


def helper(action):
    if not helper_present():
        raise RuntimeError('The scoped Classic page scan helper is unavailable.')
    return ['/usr/bin/sudo', '-kn', '--', str(HELPER), str(action)]


class ClassicScan:
    def __init__(self, playback, harness, sink):
        self.playback = playback
        self.harness = harness
        self.sink = sink
        self.runtime = playback.runtime.parent
        self.lock = Lock()
        self.requested = False
        self.state = 'off'
        self.message = 'SteamOS controls page scanning.'
        self.readback = None
        self.observed_at_ms = None
        self.observed_monotonic = None
        self.helper_available = False

    def status(self):
        with self.lock:
            fresh = self.observed_monotonic is not None and time.monotonic() - self.observed_monotonic <= 5
            return dict(requested=self.requested, state=self.state, message=self.message,
                        page_scan=self.readback if fresh else None,
                        observed_at_ms=self.observed_at_ms if fresh else None,
                        helper_available=self.helper_available)

    def capture_readback(self):
        if self.playback.onboard_headphones() is None:
            return None
        return self.status()['page_scan']

    def request(self, enabled):
        with self.lock:
            if enabled and not self.helper_available:
                raise ValueError('The scoped Classic page scan helper is unavailable.')
            if enabled and self.state == 'restoring':
                raise ValueError('Wait for the original scan state to return.')
            self.requested = enabled
            if not enabled and self.state in ('starting', 'held'):
                self.state, self.message = 'restoring', 'Restoring the original Bluetooth scan policy…'
        return self.status()

    def update(self, state, message):
        with self.lock:
            self.state, self.message = state, message

    def sample(self):
        try:
            scan = physical_scan()
        except FAILURES:
            scan = None
        with self.lock:
            self.readback = scan.page_scan if scan is not None else None
            self.observed_at_ms = time.time_ns() // 1_000_000 if scan is not None else None
            self.observed_monotonic = time.monotonic() if scan is not None else None
        return scan

    def wanted(self):
        with self.lock:
            return self.requested and not self.playback.stop.is_set()

    def eligible_edge(self):
        if not self.wanted() or self.harness.external_capture_active():
            return None
        address = self.playback.onboard_headphones()
        if address is None or command(['/usr/bin/pactl', 'get-default-sink'], timeout=2) != self.sink:
            return None
        dev = '/org/bluez/hci0/dev_' + address.upper().replace(':', '_')
        args = ['/usr/bin/busctl', '--system', 'get-property', 'org.bluez', dev, 'org.bluez.Device1']
        try:
            return address if all(command(args + [prop], timeout=2) == 'b true'
                                  for prop in ('Connected', 'Paired')) else None
        except (OSError, subprocess.SubprocessError):
            return None

    def restore(self, child, initial, mode, policy):
        self.update('restoring', 'Restoring the original Bluetooth scan policy…')
        try:
            child.stdin.close()
            child.wait(timeout=8)
        except subprocess.TimeoutExpired:
            try:
                command(helper('stop'), timeout=8)
                child.wait(timeout=3)
            except FAILURES:
                pass
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline:
            try:
                if idle(UNIT) and self.sample() == initial and management_settings() == mode and saved_policy() == policy:
                    return
            except FAILURES:
                pass
            time.sleep(.4)
        raise RuntimeError('The original Bluetooth scan state could not be verified.')

    def hold(self, address):
        initial = self.sample()
        mode, policy = management_settings(), saved_policy()
        if (initial is None or not initial.page_scan or initial.inquiry_scan or
                not {'powered', 'br/edr'} <= mode or {'connectable', 'discoverable', 'fast-connectable'} & mode
                or not idle(UNIT) or not idle(TRIAL)):
            raise RuntimeError('The adapter is outside the reviewed scan baseline or another trial is active.')
        if command(helper('verify'), timeout=3) != 'Edge scan access ready':
            raise RuntimeError('The scoped Classic page scan authorization could not be verified.')
        if self.eligible_edge() != address:
            return
        paused = replace(initial, page_scan=False)
        self.update('starting', 'Waiting for the adapter to confirm that page scan is paused…')
        deadline = time.monotonic() + LEASE_SECONDS - 7
        child = subprocess.Popen(helper(LEASE_SECONDS), stdin=subprocess.PIPE, stdout=subprocess.DEVNULL)
        try:
            ready_by = time.monotonic() + 7
            while self.sample() != paused or idle(UNIT):
                if not self.wanted():
                    return
                if child.poll() is not None or time.monotonic() >= ready_by:
                    raise RuntimeError('The adapter did not confirm the scan pause.')
                self.playback.stop.wait(.15)
            while self.eligible_edge() == address and child.poll() is None and time.monotonic() < deadline:
                if self.sample() != paused or management_settings() != mode:
                    raise RuntimeError('Bluetooth scan or management state changed during the hold.')
                self.update('held', 'Page scan paused for the selected Edge headphones.')
                if self.playback.stop.wait(.75):
                    break
        finally:
            self.restore(child, initial, mode, policy)

    def run(self):
        while not self.playback.stop.is_set():
            available = helper_present()
            with self.lock:
                self.helper_available = available
            self.sample()
            if not self.wanted():
                with self.lock:
                    if not self.requested and self.state != 'error':
                        self.state, self.message = 'off', 'SteamOS controls page scanning.'
                self.playback.stop.wait(2)
                continue
            try:
                self.update('waiting', 'Waiting for a connected Edge with its jack plugged in and its output selected.')
                address = self.eligible_edge()
                if address:
                    with (self.runtime / 'edge-classic-page-scan.lock').open('a') as lock:
                        try:
                            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        except BlockingIOError:
                            self.update('waiting', 'Waiting for the other Bluetooth test to finish.')
                        else:
                            self.hold(address)
                if not self.wanted():
                    self.update('off', 'SteamOS controls page scanning.')
            except FAILURES as error:
                with self.lock:
                    self.requested = False
                    self.state = 'error'
                    self.message = str(error) if type(error) is RuntimeError else 'Bluetooth scan access or readback failed.'
            self.playback.stop.wait(.75)

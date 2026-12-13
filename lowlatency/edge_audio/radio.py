"""Read Classic page scan and optionally lease the reviewed Steam Deck hold."""

from configparser import ConfigParser, Error as ConfigError
from dataclasses import dataclass, replace
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import subprocess
from threading import Lock
import time

from device import command, sink_status
from sender_state import atomic_write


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


def scan_checkpoint(scan, mode, policy):
    return {"adapter": str(scan.adapter), "page_scan": scan.page_scan, "inquiry_scan": scan.inquiry_scan,
            "management": sorted(mode), "policy_sha256": policy.hex()}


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


def page_scan_parameters():
    params = command(['/usr/bin/hciconfig', 'hci0', 'pageparms'], timeout=2)
    slots = re.search(r'Page interval:\s+(\d+) slots.*window:\s+(\d+) slots', params)
    if not slots:
        raise RuntimeError('The adapter did not report page scan parameters.')
    interval, window = map(int, slots.groups())
    if not 0 < window <= interval <= 0xffff:
        raise RuntimeError('The adapter reported invalid page scan parameters.')
    return interval, window


def saved_policy():
    contents = Path('/etc/bluetooth/main.conf').read_bytes()
    config = ConfigParser(interpolation=None, strict=False)
    config.read_string(contents.decode())
    if config.getboolean('General', 'FastConnectable', fallback=False) or page_scan_parameters() != (2048, 18):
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
    def __init__(self, playback, harness, sink, *, requested=False):
        self.playback = playback
        self.harness = harness
        self.sink = sink
        self.runtime = playback.runtime.parent
        self.checkpoint = playback.runtime / 'classic-scan-baseline.json'
        self.lock = Lock()
        self.requested_at_start = requested
        self.requested = requested
        self.state = 'waiting' if requested else 'off'
        self.message = ('Waiting to check the scoped Classic page scan helper.' if requested
                        else 'SteamOS controls page scanning.')
        self.readback = None
        self.observed_at_ms = None
        self.observed_monotonic = None
        self.restored_at_ms = None
        self.helper_available = False

    def status(self):
        with self.lock:
            fresh = self.observed_monotonic is not None and time.monotonic() - self.observed_monotonic <= 5
            return dict(requested=self.requested, requested_at_start=self.requested_at_start,
                        state=self.state, message=self.message,
                        page_scan=self.readback if fresh else None,
                        observed_at_ms=self.observed_at_ms if fresh else None,
                        restored_at_ms=self.restored_at_ms,
                        helper_available=self.helper_available)

    def capture_readback(self):
        onboard = self.playback.onboard_headphones() is not None
        status = self.status()
        return {"page_scan": status['page_scan'] if onboard else None,
                "scan_experiment_state": status['state'], "scan_experiment_requested": status['requested']}

    def capture_page_timing(self):
        target = self.playback.onboard_headphones()
        if target is None or self.status()['page_scan'] is None:
            return None
        try:
            interval, window = page_scan_parameters()
        except FAILURES:
            return None
        if self.playback.onboard_headphones() != target or self.status()['page_scan'] is None:
            return None
        return {"interval_slots": interval, "window_slots": window, "observed_at_ms": time.time_ns() // 1_000_000}

    def request(self, enabled):
        with self.lock:
            if enabled and not self.helper_available:
                raise ValueError('The scoped Classic page scan helper is unavailable.')
            if enabled and (self.state == 'restoring' or os.path.lexists(self.checkpoint)):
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
        target = self.playback.onboard_headphones()
        if target is None or command(['/usr/bin/pactl', 'get-default-sink'], timeout=2) != self.sink:
            return None
        address, instance = target
        if sink_status(self.sink, instance) is not True:
            return None
        dev = '/org/bluez/hci0/dev_' + address.upper().replace(':', '_')
        args = ['/usr/bin/busctl', '--system', 'get-property', 'org.bluez', dev, 'org.bluez.Device1']
        try:
            if not all(command(args + [prop], timeout=2) == 'b true' for prop in ('Connected', 'Paired')):
                return None
        except (OSError, subprocess.SubprocessError):
            return None
        if self.wanted() and self.playback.onboard_headphones() == target:
            return target
        return None

    def baseline_returned(self, checkpoint):
        scan = self.sample()
        return (scan is not None and idle(UNIT) and idle(TRIAL)
                and scan_checkpoint(scan, management_settings(), saved_policy()) == checkpoint)

    def finish_restore(self):
        self.checkpoint.unlink()
        with self.lock:
            self.restored_at_ms = time.time_ns() // 1_000_000

    def observe_previous_hold(self):
        if not os.path.lexists(self.checkpoint):
            return False
        try:
            fd = os.open(self.checkpoint, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
            with os.fdopen(fd, encoding='utf-8') as source:
                if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
                    raise ValueError('Unexpected scan checkpoint file.')
                checkpoint = json.loads(source.read(4096))
            if self.baseline_returned(checkpoint):
                self.finish_restore()
                self.update('off', 'The Bluetooth scan policy returned after the previous hold.')
                return True
            self.update('restoring', 'Previous hold ended or is expiring. Waiting to confirm the original scan policy.')
        except FAILURES:
            self.update('restoring', 'The previous hold’s Bluetooth scan policy is still unconfirmed.')
        return True

    def restore(self, child, checkpoint):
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
                if self.baseline_returned(checkpoint):
                    self.finish_restore()
                    return
            except FAILURES:
                pass
            time.sleep(.4)
        raise RuntimeError('The original Bluetooth scan state could not be verified.')

    def hold(self, target):
        initial = self.sample()
        mode, policy = management_settings(), saved_policy()
        if (initial is None or not initial.page_scan or initial.inquiry_scan or
                not {'powered', 'br/edr'} <= mode or {'connectable', 'discoverable', 'fast-connectable'} & mode
                or not idle(UNIT) or not idle(TRIAL)):
            raise RuntimeError('The adapter is outside the reviewed scan baseline or another trial is active.')
        if command(helper('verify'), timeout=3) != 'Edge scan access ready':
            raise RuntimeError('The scoped Classic page scan authorization could not be verified.')
        if self.eligible_edge() != target:
            return
        paused = replace(initial, page_scan=False)
        self.update('starting', 'Waiting for the adapter to confirm that page scan is paused…')
        checkpoint = scan_checkpoint(initial, mode, policy)
        atomic_write(self.checkpoint, json.dumps(checkpoint) + '\n')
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
            while self.eligible_edge() == target and child.poll() is None and time.monotonic() < deadline:
                if self.sample() != paused or management_settings() != mode:
                    raise RuntimeError('Bluetooth scan or management state changed during the hold.')
                self.update('held', 'Page scan paused for the selected Edge headphones.')
                if self.playback.stop.wait(.75):
                    break
        finally:
            self.restore(child, checkpoint)

    def run(self):
        while not self.playback.stop.is_set():
            available = helper_present()
            with self.lock:
                self.helper_available = available
            if self.observe_previous_hold():
                self.playback.stop.wait(2)
                continue
            self.sample()
            if not self.wanted():
                with self.lock:
                    if not self.requested and self.state != 'error':
                        self.state, self.message = 'off', 'SteamOS controls page scanning.'
                self.playback.stop.wait(2)
                continue
            try:
                if not available:
                    raise RuntimeError('The scoped Classic page scan helper is unavailable. SteamOS controls page scanning.')
                self.update('waiting', 'Waiting for a connected Edge with its jack plugged in and its output selected.')
                target = self.eligible_edge()
                if target:
                    with (self.runtime / 'edge-classic-page-scan.lock').open('a') as lock:
                        try:
                            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        except BlockingIOError:
                            self.update('waiting', 'Waiting for the other Bluetooth test to finish.')
                        else:
                            self.hold(target)
                if not self.wanted():
                    self.update('off', 'SteamOS controls page scanning.')
            except FAILURES as error:
                with self.lock:
                    self.requested = False
                    self.state = 'error'
                    self.message = str(error) if type(error) is RuntimeError else 'Bluetooth scan access or readback failed.'
            self.playback.stop.wait(.75)

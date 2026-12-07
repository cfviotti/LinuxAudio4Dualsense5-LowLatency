"""Measure Deck/Windows monotonic-time alignment over the existing capture SSH path."""

import base64
from contextlib import contextmanager
import os
import select
import subprocess
import time


from clock_alignment import Echo
from wasapi_stream import MAX_CAPTURE_SECONDS


SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$listener = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, 0)
$listener.Start()
try {
    [Console]::WriteLine("$($listener.LocalEndpoint.Port) $([Diagnostics.Stopwatch]::Frequency)")
    $pending = $listener.AcceptTcpClientAsync()
    if (!$pending.Wait(8000)) { throw 'No clock client' }
    $client = $pending.Result
    try {
        $listener.Stop()
        $client.NoDelay = $true
        $stream = $client.GetStream()
        $stream.ReadTimeout = 3000
        $outputStream = [IO.StreamWriter]::new($stream)
        $outputStream.AutoFlush = $true
        for ($i = 0; $i -lt 40; $i++) {
            $number = $stream.ReadByte()
            $arrive = [Diagnostics.Stopwatch]::GetTimestamp()
            if ($number -ne $i) { throw 'Wrong sequence' }
            $send = [Diagnostics.Stopwatch]::GetTimestamp()
            $outputStream.WriteLine("$number $arrive $send")
        }
    } finally { $client.Dispose() }
} finally {
    $listener.Stop()
}
"""


def read_line(stream, timeout):
    data = bytearray()
    deadline = time.monotonic() + timeout
    while len(data) < 128:
        if not select.select([stream], [], [], max(0, deadline - time.monotonic()))[0]:
            raise TimeoutError('Windows clock echo did not arrive.')
        byte = os.read(stream.fileno(), 1)
        if byte == b'\n':
            return data.decode('ascii').strip()
        if not byte:
            raise EOFError('Windows clock echo closed unexpectedly.')
        data.extend(byte)
    raise ValueError('Overlong Windows clock echo response.')


@contextmanager
def child(command):
    proc = subprocess.Popen(command,
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)
    try:
        yield proc
    finally:
        proc.stdin.close()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=3)
        proc.stdout.close()


def plan(seconds=None):
    if seconds is None:
        return 40, .05, None
    if type(seconds) is not int or not 3 <= seconds <= 45:
        raise ValueError('Clock series duration must be 3–45 seconds.')
    count = 4 * seconds
    # Leave two seconds for bounded round trips and terminal cleanup while
    # spanning the middle of a shorter native capture with before/after echoes.
    return count, (seconds - 2) / (count - 1), seconds


def script_for(count):
    anchor = 'for ($i = 0; $i -lt 40; $i++)'
    if SCRIPT.count(anchor) != 1 or not 4 <= count <= 180:
        raise ValueError('The bounded one-byte echo protocol changed.')
    return SCRIPT.replace(anchor, f'for ($i = 0; $i -lt {count}; $i++)')


def capture(ssh, seconds=None, *, on_echo=None, cancel=None, live=False):
    if live:
        if type(seconds) is not int or not 3 <= seconds <= MAX_CAPTURE_SECONDS:
            raise ValueError(f'Live clock series duration must be 3–{MAX_CAPTURE_SECONDS} seconds.')
        count, interval, limit = seconds - 1, 1, seconds
        script = SCRIPT.replace('$i -lt 40', f'$i -lt {count}').replace('$number -ne $i', '$number -ne ($i % 256)')
    else:
        count, interval, limit = plan(seconds)
        script = script_for(count)
    encoded = base64.b64encode(script.encode('utf-16le')).decode('ascii')
    with child([*ssh, 'powershell.exe', '-NoProfile', '-NonInteractive', '-EncodedCommand', encoded]) as listener:
        port, frequency = map(int, read_line(listener.stdout, 12).split())
        if not 1_000 <= frequency <= 10**10 or not 1024 <= port <= 65535:
            raise ValueError('Unexpected QPC frequency.')
        # Forward directly to Windows loopback. The Windows SSH shell buffers its own stdin.
        forward = [*ssh[:-1], '-W', f'127.0.0.1:{port}', ssh[-1]]
        with child(forward) as proc:
            echoes = []
            started = time.monotonic()
            for i in range(count):
                if cancel is not None and cancel.is_set():
                    break
                if limit is not None and time.monotonic() >= started + limit:
                    raise TimeoutError('Bounded clock series ran past its time limit.')
                send = time.monotonic_ns()
                sequence = i % 256
                proc.stdin.write(bytes((sequence,)))
                remaining = started + limit - time.monotonic() if limit is not None else None
                if remaining is not None and remaining <= 0:
                    raise TimeoutError('Bounded clock series ran past its time limit.')
                timeout = 6 if i == 0 else 2
                if remaining is not None:
                    timeout = min(timeout, remaining)
                line = read_line(proc.stdout, timeout)
                received = time.monotonic_ns()
                seq, w_recv, w_send = map(int, line.split())
                if seq != sequence or not 0 < w_recv <= w_send:
                    raise ValueError('Unordered QPC clock echo.')
                echoes.append(Echo(send, w_recv * 10**9 // frequency, w_send * 10**9 // frequency, received))
                if i > 0 and on_echo is not None:
                    on_echo(echoes[-1])
                if limit is None:
                    time.sleep(interval)
                elif i + 1 < count:
                    time.sleep(max(0, started + (i + 1) * interval - time.monotonic()))
            return frequency, echoes[1:]  # Exclude the SSH channel setup round trip.

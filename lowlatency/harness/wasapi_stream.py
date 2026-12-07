"""Bounded, ephemeral WASAPI float stream over the approved SSH alias.

Importing this module does not access the network or an audio device. PCM stays
in memory. QPC values are Windows 100 ns units, not Deck monotonic timestamps.
"""
from dataclasses import dataclass
import base64
import hashlib
import os
from pathlib import Path
import re
import select
import struct
import subprocess
import threading
import time


SOURCE = Path(__file__).with_name('EdgeWasapiCapture.cs')
SOURCE_SHA = 'c95e7dc5eaac8748a83faf07205ad26c041bb542a46571a231f5cef75d635db4'
HEADER = struct.Struct('<8sHHIIII')
RECORD = struct.Struct('<IIQQQI')
MAGIC = b'EWASAPI1'
END = 0x80000000
MAX_SOURCE = 128 * 1024
MAX_CAPTURE_SECONDS = 500
STARTUP_STAGES = {
    'EW_STAGE_SOURCE_RECEIVED': 'Windows received the recorder source. PowerShell did not confirm compilation. Check Add-Type support.',
    'EW_STAGE_COMPILED': 'Windows did not confirm one active input with the saved Line In name. Check the name in Harness and Windows.',
    'EW_STAGE_ENDPOINT_FOUND': 'Windows found the named input. The recorder could not verify the endpoint. Check that Line In is still active.',
    'EW_STAGE_ENDPOINT_VERIFIED': 'Windows verified the input. Capture did not start. Check the stereo Line In format and whether another app has exclusive access.',
    'EW_STAGE_CLIENT_STARTED': 'Windows started capture. The Deck did not receive a complete recorder header.',
}


def valid_duration(seconds):
    return type(seconds) is int and (seconds == 3 or 12 <= seconds <= MAX_CAPTURE_SECONDS)


@dataclass(frozen=True)
class StreamFormat:
    rate: int
    channels: int
    block_align: int
    encoding: str = 'float32le'


@dataclass(frozen=True)
class Packet:
    first_frame: int
    frames: int
    device_position: int
    qpc_100ns: int
    flags: int
    payload: bytes


def generated_source():
    """Preserve the pinned COM declarations and endpoint verifier verbatim."""
    raw = SOURCE.read_bytes()
    if hashlib.sha256(raw).hexdigest() != SOURCE_SHA:
        raise ValueError('Reviewed WASAPI source changed.')
    original = raw.decode('utf-8')
    anchor = '    public static EdgeWasapiResult Record('
    if original.count(anchor) != 1:
        raise ValueError('Reviewed source entry point changed.')
    prefix = original[:original.index(anchor)]
    method = STREAM_METHOD.replace('@MAX_CAPTURE_SECONDS@', str(MAX_CAPTURE_SECONDS))
    return (prefix + method).encode('utf-8')


# Generated C# stays in the receiving PowerShell process only. A timer kills
# that owned process on an unexpectedly blocked COM call or output pipe.
STREAM_METHOD = r'''
    public static void StreamRecord(string endpointId, int seconds) {
        if (String.IsNullOrWhiteSpace(endpointId) || (seconds != 3 && (seconds < 12 || seconds > @MAX_CAPTURE_SECONDS@)))
            throw new ArgumentException("invalid bounded stream request");
        IEdgeMMDeviceEnumerator enumerator = null;
        IEdgeMMDevice device = null;
        IEdgeAudioClient client = null;
        IEdgeCaptureClient capture = null;
        IntPtr mixFormat = IntPtr.Zero;
        bool started = false;
        Timer watchdog = new Timer(_ => { try { Process.GetCurrentProcess().Kill(); } catch { } },
                                   null, (seconds + 15) * 1000, Timeout.Infinite);
        try {
            enumerator = (IEdgeMMDeviceEnumerator)new EdgeMMDeviceEnumeratorClass();
            device = enumerator.GetDevice(endpointId);
            if (device.GetState() != 1 || !String.Equals(device.GetId(), endpointId, StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException("endpoint inactive or changed");
            Guid clientId = new Guid("1CB9AD4C-DBFA-4c32-B178-C2F568A703B2");
            client = (IEdgeAudioClient)device.Activate(ref clientId, CLSCTX_ALL, IntPtr.Zero);
            mixFormat = client.GetMixFormat();
            if (mixFormat == IntPtr.Zero) throw new InvalidDataException("missing format");
            int tag = (ushort)Marshal.ReadInt16(mixFormat, 0);
            int channels = (ushort)Marshal.ReadInt16(mixFormat, 2);
            int rate = Marshal.ReadInt32(mixFormat, 4);
            int bytesPerSecond = Marshal.ReadInt32(mixFormat, 8);
            int align = (ushort)Marshal.ReadInt16(mixFormat, 12);
            int bits = (ushort)Marshal.ReadInt16(mixFormat, 14);
            int extra = (ushort)Marshal.ReadInt16(mixFormat, 16);
            bool floating = tag == 3 && extra == 0;
            if (tag == 0xfffe && extra >= 22) {
                int valid = (ushort)Marshal.ReadInt16(mixFormat, 18);
                int mask = Marshal.ReadInt32(mixFormat, 20);
                Guid sub = (Guid)Marshal.PtrToStructure(IntPtr.Add(mixFormat, 24), typeof(Guid));
                floating = valid == 32 && (mask == 0 || mask == 3) &&
                    sub == new Guid("00000003-0000-0010-8000-00aa00389b71");
            }
            if (!floating || channels != 2 || (rate != 44100 && rate != 48000) ||
                align != 8 || bits != 32 || bytesPerSecond != rate * align || extra > 40)
                throw new InvalidDataException("expected stereo native float format");
            client.Initialize(0, 0, 10000000, 0, mixFormat, IntPtr.Zero);
            Guid captureId = new Guid("C8ADBD64-E71E-48a0-A4DE-185C395CD317");
            capture = (IEdgeCaptureClient)client.GetService(ref captureId);
            using (var writer = new BinaryWriter(Console.OpenStandardOutput(), Encoding.ASCII, true)) {
                client.Start(); started = true;
                Console.Error.WriteLine("EW_STAGE_CLIENT_STARTED");
                writer.Write(Encoding.ASCII.GetBytes("EWASAPI1"));
                writer.Write((ushort)1); writer.Write((ushort)28);
                writer.Write((uint)rate); writer.Write((uint)channels);
                writer.Write((uint)align); writer.Write((uint)1);
                writer.Flush();
                var elapsed = Stopwatch.StartNew();
                ulong total = 0;
                while (elapsed.Elapsed.TotalSeconds < seconds) {
                    uint next = capture.GetNextPacketSize();
                    if (next == 0) { Thread.Sleep(2); continue; }
                    if (next > (uint)(rate * 2)) throw new InvalidDataException("packet bound");
                    IntPtr data; uint frames, flags; ulong devicePos, qpc;
                    capture.GetBuffer(out data, out frames, out flags, out devicePos, out qpc);
                    try {
                        if (frames != next || frames == 0 || (flags & ~7u) != 0)
                            throw new InvalidDataException("invalid packet");
                        int count = checked((int)(frames * (uint)align));
                        if (total + frames > (ulong)rate * (ulong)(seconds + 1))
                            throw new InvalidDataException("duration bound");
                        byte[] bytes = new byte[count];
                        if ((flags & SILENT) == 0) {
                            if (data == IntPtr.Zero) throw new InvalidDataException("null packet");
                            Marshal.Copy(data, bytes, 0, count);
                        }
                        writer.Write((uint)count); writer.Write(frames); writer.Write(total);
                        writer.Write(devicePos); writer.Write(qpc); writer.Write(flags);
                        writer.Write(bytes); writer.Flush();
                        total += frames;
                    } finally { capture.ReleaseBuffer(frames); }
                }
                client.Stop(); started = false;
                if (total < (ulong)rate * (ulong)(seconds - 1))
                    throw new InvalidDataException("short capture");
                writer.Write((uint)0); writer.Write((uint)0); writer.Write(total);
                writer.Write((ulong)0); writer.Write((ulong)0); writer.Write(0x80000000u);
                writer.Flush();
            }
        } finally {
            if (started && client != null) { try { client.Stop(); } catch { } }
            if (mixFormat != IntPtr.Zero) Marshal.FreeCoTaskMem(mixFormat);
            if (capture != null) Marshal.ReleaseComObject(capture);
            if (client != null) Marshal.ReleaseComObject(client);
            if (device != null) Marshal.ReleaseComObject(device);
            if (enumerator != null) Marshal.ReleaseComObject(enumerator);
            watchdog.Dispose();
        }
    }
}
'''


def encoded(script):
    value = base64.b64encode(script.encode('utf-16le')).decode('ascii')
    if len(value) >= 7900:
        raise ValueError('Remote command exceeds the guarded Windows limit.')
    return value


def remote_script(friendly_name, seconds, token):
    if (not friendly_name or len(friendly_name) > 240 or
            any(ord(c) < 32 for c in friendly_name) or
            not valid_duration(seconds) or not re.fullmatch('[0-9a-f]{24}', token)):
        raise ValueError('Invalid bounded capture request.')
    name = base64.b64encode(friendly_name.encode('utf-8')).decode('ascii')
    return fr'''$ErrorActionPreference='Stop'
$WarningPreference='Stop'
$ProgressPreference='SilentlyContinue'
# unique capture token {token}
$source=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String([Console]::In.ReadToEnd()))
[Console]::Error.WriteLine('EW_STAGE_SOURCE_RECEIVED')
Add-Type -TypeDefinition $source -ErrorAction Stop
[Console]::Error.WriteLine('EW_STAGE_COMPILED')
$friendly=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{name}'))
$found=@(Get-PnpDevice -Class AudioEndpoint | Where-Object {{ $_.FriendlyName -eq $friendly -and $_.Status -eq 'OK' }})
if ($found.Count -ne 1) {{ throw 'endpoint_not_unique_or_inactive' }}
[Console]::Error.WriteLine('EW_STAGE_ENDPOINT_FOUND')
$prefix='SWD\MMDEVAPI\'
if (-not $found[0].InstanceId.StartsWith($prefix)) {{ throw 'endpoint_prefix_mismatch' }}
$id=$found[0].InstanceId.Substring($prefix.Length)
if (-not [EdgeWasapiCapture]::VerifyEndpoint($id)) {{ throw 'endpoint_identity_mismatch' }}
[Console]::Error.WriteLine('EW_STAGE_ENDPOINT_VERIFIED')
[EdgeWasapiCapture]::StreamRecord($id,{seconds})
'''


def cleanup_script(script, seconds=20):
    """Stop only the exact unique encoded capture, confirming it is gone."""
    if not valid_duration(seconds):
        raise ValueError('Invalid recorder cleanup duration.')
    digest = hashlib.sha256(encoded(script).encode('ascii')).hexdigest()
    return fr'''$ErrorActionPreference='Stop'
$expected='{digest}'
function Match-Recorder($p) {{
  if (-not $p -or -not $p.CommandLine) {{ return $false }}
  $m=[regex]::Match($p.CommandLine,'(?i)(?:^|\s)-EncodedCommand\s+([A-Za-z0-9+/=]+)(?:\s|$)')
  if (-not $m.Success) {{ return $false }}
  $sha=[Security.Cryptography.SHA256]::Create()
  try {{ $b=[Text.Encoding]::ASCII.GetBytes($m.Groups[1].Value); $h=([BitConverter]::ToString($sha.ComputeHash($b))).Replace('-','').ToLowerInvariant() }}
  finally {{ $sha.Dispose() }}
  return ($h -eq $expected)
}}
$matches=@(Get-CimInstance Win32_Process -Filter "name='powershell.exe'" | Where-Object {{ Match-Recorder $_ }})
if ($matches.Count -gt 1) {{ throw 'multiple_exact_recorders' }}
if ($matches.Count -eq 1) {{
  $age=([DateTime]::Now-$matches[0].CreationDate).TotalSeconds
  if ($age -lt 0 -or $age -gt {seconds + 45}) {{ throw 'recorder_age_outside_bound' }}
  $current=Get-CimInstance Win32_Process -Filter ('ProcessId='+$matches[0].ProcessId)
  if ($current) {{
    if ($current.CreationDate -ne $matches[0].CreationDate -or -not (Match-Recorder $current)) {{ throw 'recorder_identity_changed' }}
    Stop-Process -Id $current.ProcessId -Force -ErrorAction Stop
    for ($i=0; $i -lt 10; $i++) {{
      Start-Sleep -Milliseconds 200
      $left=Get-CimInstance Win32_Process -Filter ('ProcessId='+$current.ProcessId)
      if (-not $left -or $left.CreationDate -ne $current.CreationDate) {{ break }}
    }}
    if ($left -and $left.CreationDate -eq $current.CreationDate) {{ throw 'recorder_still_running' }}
  }}
}}
$left=@(Get-CimInstance Win32_Process -Filter "name='powershell.exe'" | Where-Object {{ Match-Recorder $_ }})
if ($left.Count -ne 0) {{ throw 'recorder_still_present' }}
[Console]::Out.WriteLine('STREAM_CLEANUP_OK')
'''


def ssh_command(ssh, script):
    return [*ssh, 'powershell.exe', '-NoProfile', '-NonInteractive',
            '-EncodedCommand', encoded(script)]


def parse_header(raw):
    if len(raw) != HEADER.size:
        raise ValueError('Truncated WASAPI stream header.')
    magic, version, size, rate, channels, align, encoding = HEADER.unpack(raw)
    if (magic != MAGIC or version != 1 or size != HEADER.size or rate not in (44100, 48000)
            or channels != 2 or align != 8 or encoding != 1):
        raise ValueError('Unexpected WASAPI stream format.')
    return StreamFormat(rate, channels, align)


def parse_record(raw, fmt, expected, max_frames):
    if len(raw) != RECORD.size:
        raise ValueError('Truncated WASAPI record header.')
    length, frames, first, device, qpc, flags = RECORD.unpack(raw)
    if frames == 0 and length == 0 and flags == END and first == expected and device == qpc == 0:
        return None
    if (first != expected or not 0 < frames <= fmt.rate * 2 or length != frames * fmt.block_align
            or first + frames > max_frames or flags & ~7):
        raise ValueError('Invalid WASAPI record framing.')
    return length, frames, first, device, qpc, flags


class WasapiStream:
    def __init__(self, ssh, friendly_name, seconds=20, cancel=None):
        self.ssh = ssh
        if not valid_duration(seconds):
            raise ValueError(f'Capture duration must be 3 seconds or 12–{MAX_CAPTURE_SECONDS} seconds.')
        self.friendly_name = friendly_name
        self.seconds = seconds
        self.cancel = cancel if cancel is not None else threading.Event()
        self.script = remote_script(friendly_name, seconds, os.urandom(12).hex())
        self.cleanup = cleanup_script(self.script, seconds)
        # Reject oversized commands before starting any remote process.
        encoded(self.cleanup)
        self.proc = None
        self.format = None
        self.source_sha256 = None
        self.expected = 0
        self.finished = False
        self.cleanup_confirmed = False
        self.deadline = None
        self._stderr = bytearray()
        self._stderr_thread = None
        self.startup_retried = False
        self.first_attempt_stages = []
        self._started = False

    def _drain_stderr(self, stream):
        # Keep a small diagnostic prefix but drain all output to avoid a
        # blocked remote process. Only exact known stage tokens are exposed.
        while True:
            chunk = stream.read(4096)
            if not chunk:
                break
            if len(self._stderr) < 65536:
                self._stderr.extend(chunk[:65536 - len(self._stderr)])

    def stages(self):
        return [line for line in self._stderr.decode('ascii', errors='replace').splitlines()
                if line in STARTUP_STAGES]

    def startup_failure(self):
        stages = self.stages()
        if stages:
            return STARTUP_STAGES[stages[-1]]
        if b'Host key verification failed' in self._stderr or b'REMOTE HOST IDENTIFICATION HAS CHANGED' in self._stderr:
            return 'SSH could not verify the Windows host key. Check the saved host key for the recorder alias.'
        if b'Permission denied (' in self._stderr:
            return 'Windows rejected SSH authentication. Check key access for the recorder alias.'
        return 'The Windows recorder did not acknowledge startup. Check the saved SSH alias and that Windows is reachable.'

    def _read(self, count, deadline):
        out = bytearray()
        fd = self.proc.stdout.fileno()
        while len(out) < count:
            if self.cancel.is_set():
                raise InterruptedError('WASAPI stream cancelled.')
            left = deadline - time.monotonic()
            if left <= 0:
                raise TimeoutError('WASAPI stream read timed out.')
            if not select.select([fd], [], [], min(.2, left))[0]:
                continue
            chunk = os.read(fd, count - len(out))
            if not chunk:
                raise EOFError('WASAPI stream ended before the explicit end marker.')
            out.extend(chunk)
        return bytes(out)

    def __enter__(self):
        if self._started:
            raise RuntimeError('Capture object cannot be reused.')
        self._started = True
        try:
            return self._start_with_retry()
        except (TimeoutError, EOFError, BrokenPipeError) as error:
            raise RuntimeError(self.startup_failure()) from error

    def _start_with_retry(self):
        try:
            return self._start_once()
        except TimeoutError:
            # Only a pre-header timeout qualifies. _start_once always attempts
            # exact cleanup first, and a failed cleanup raises instead.
            if not self.cleanup_confirmed or self.cancel.is_set():
                raise
            self.first_attempt_stages = self.stages()
            self.startup_retried = True
            self.script = remote_script(self.friendly_name, self.seconds, os.urandom(12).hex())
            self.cleanup = cleanup_script(self.script, self.seconds)
            encoded(self.cleanup)
            self.cleanup_confirmed = False
            self._stderr = bytearray()
            self._stderr_thread = None
            return self._start_once()

    def _start_once(self):
        if self.proc is not None:
            raise RuntimeError('Capture already started.')
        env = os.environ.copy()
        env.pop('LD_PRELOAD', None)
        self.proc = subprocess.Popen(ssh_command(self.ssh, self.script), stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     bufsize=0, env=env)
        self._stderr_thread = threading.Thread(target=self._drain_stderr,
                                                args=(self.proc.stderr,), daemon=True)
        self._stderr_thread.start()
        try:
            generated = generated_source()
            self.source_sha256 = hashlib.sha256(generated).hexdigest()
            source = base64.b64encode(generated)
            if not 0 < len(source) <= MAX_SOURCE:
                raise ValueError('C# source exceeds the upload bound.')
            fd = self.proc.stdin.fileno()
            os.set_blocking(fd, False)
            deadline = time.monotonic() + 5
            sent = 0
            while sent < len(source):
                if self.cancel.is_set():
                    raise InterruptedError('WASAPI stream cancelled.')
                left = deadline - time.monotonic()
                if left <= 0:
                    raise TimeoutError('WASAPI source upload timed out.')
                if not select.select([], [fd], [], min(.2, left))[1]:
                    continue
                try:
                    sent += os.write(fd, source[sent:])
                except BlockingIOError:
                    continue
            self.proc.stdin.close()
            self.proc.stdin = None
            self.format = parse_header(self._read(HEADER.size, time.monotonic() + 15))
            self.deadline = time.monotonic() + self.seconds + 10
            return self
        except BaseException as error:
            try:
                self.close()
            except (OSError, RuntimeError, subprocess.SubprocessError) as cleanup_error:
                if isinstance(error, (TimeoutError, EOFError, BrokenPipeError)):
                    raise RuntimeError(self.startup_failure() + ' Recorder cleanup could not be confirmed.') from cleanup_error
                raise
            raise

    def __iter__(self):
        if self.format is None:
            raise RuntimeError('Capture has not started.')
        while not self.finished:
            raw = self._read(RECORD.size, min(self.deadline, time.monotonic() + 7))
            record = parse_record(raw, self.format, self.expected,
                                  self.format.rate * (self.seconds + 1))
            if record is None:
                if self.expected < self.format.rate * (self.seconds - 1):
                    raise ValueError('WASAPI stream ended too early.')
                try:
                    status = self.proc.wait(timeout=5)
                except subprocess.TimeoutExpired as exc:
                    raise TimeoutError('Remote capture did not exit after its end marker.') from exc
                if status != 0 or os.read(self.proc.stdout.fileno(), 1):
                    raise ValueError('WASAPI stream exited abnormally or emitted trailing bytes.')
                self.finished = True
                break
            length, frames, first, device, qpc, flags = record
            payload = self._read(length, min(self.deadline, time.monotonic() + 7))
            self.expected += frames
            yield Packet(first, frames, device, qpc, flags, payload)

    def stop(self):
        """Request cancellation; the owning thread performs scoped cleanup."""
        self.cancel.set()

    def close(self):
        if self.proc is None:
            return
        proc = self.proc
        self.proc = None
        local_error = None
        try:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=2)
            if self._stderr_thread is not None:
                self._stderr_thread.join(timeout=2)
                if self._stderr_thread.is_alive():
                    raise RuntimeError('Owned SSH diagnostic reader did not exit.')
            for stream in (proc.stdin, proc.stdout, proc.stderr):
                if stream is not None:
                    stream.close()
        except Exception as exc:
            # A local failure must not prevent the exact remote cleanup attempt.
            local_error = exc
        env = os.environ.copy()
        env.pop('LD_PRELOAD', None)
        result = subprocess.run(ssh_command(self.ssh, self.cleanup), stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                timeout=15, env=env, check=False)
        self.cleanup_confirmed = (result.returncode == 0 and result.stdout.strip() == b'STREAM_CLEANUP_OK')
        if not self.cleanup_confirmed:
            raise RuntimeError('Exact remote WASAPI cleanup was not confirmed.')
        if local_error is not None:
            raise RuntimeError('Owned local SSH cleanup was not confirmed.') from local_error

    def __exit__(self, exc_type, exc, traceback):
        self.close()
        return False

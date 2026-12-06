// Bounded, read-only shared-mode Line In capture. Compiled by the adjacent
// PowerShell launcher with Windows' Add-Type; not built or run on the Deck.
// The interface ordering follows Microsoft's MMDevice and WASAPI headers.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;

[ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")]
internal class EdgeMMDeviceEnumeratorClass { }

[ComImport, Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"),
 InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
internal interface IEdgeMMDeviceEnumerator {
    void EnumAudioEndpoints(int flow, int stateMask, out IntPtr collection);
    void GetDefaultAudioEndpoint(int flow, int role, out IntPtr device);
    IEdgeMMDevice GetDevice([MarshalAs(UnmanagedType.LPWStr)] string id);
}

[ComImport, Guid("D666063F-1587-4E43-81F1-B948E807363F"),
 InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
internal interface IEdgeMMDevice {
    [return: MarshalAs(UnmanagedType.IUnknown)]
    object Activate(ref Guid iid, int clsCtx, IntPtr activationParams);
    void OpenPropertyStore(int access, out IntPtr store);
    [return: MarshalAs(UnmanagedType.LPWStr)] string GetId();
    int GetState();
}

[ComImport, Guid("1CB9AD4C-DBFA-4c32-B178-C2F568A703B2"),
 InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
internal interface IEdgeAudioClient {
    void Initialize(int shareMode, uint streamFlags, long bufferDuration100ns,
                    long periodicity100ns, IntPtr format, IntPtr sessionGuid);
    uint GetBufferSize();
    long GetStreamLatency();
    uint GetCurrentPadding();
    void IsFormatSupported(int shareMode, IntPtr format, out IntPtr closest);
    IntPtr GetMixFormat();
    void GetDevicePeriod(out long defaultPeriod, out long minimumPeriod);
    void Start();
    void Stop();
    void Reset();
    void SetEventHandle(IntPtr handle);
    [return: MarshalAs(UnmanagedType.IUnknown)] object GetService(ref Guid iid);
}

[ComImport, Guid("C8ADBD64-E71E-48a0-A4DE-185C395CD317"),
 InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
internal interface IEdgeCaptureClient {
    void GetBuffer(out IntPtr data, out uint frames, out uint flags,
                   out ulong devicePosition, out ulong qpcPosition100ns);
    void ReleaseBuffer(uint frames);
    uint GetNextPacketSize();
}

public sealed class EdgeWasapiResult {
    public int SampleRateHz { get; set; }
    public int Channels { get; set; }
    public int BitsPerSample { get; set; }
    public int BlockAlign { get; set; }
    public int FormatTag { get; set; }
    public long Frames { get; set; }
    public int Packets { get; set; }
    public int DiscontinuityPackets { get; set; }
    public int TimestampErrorPackets { get; set; }
    public int SilentPackets { get; set; }
    public long DurationMilliseconds { get; set; }
}

public static class EdgeWasapiCapture {
    private const int CLSCTX_ALL = 23;
    private const uint DATA_DISCONTINUITY = 0x1;
    private const uint SILENT = 0x2;
    private const uint TIMESTAMP_ERROR = 0x4;
    private const int MAX_BYTES = 32 * 1024 * 1024;

    // Read-only preflight for the SWD\MMDEVAPI\ suffix obtained from one
    // exact-name active PnP endpoint. No audio stream is opened here.
    public static bool VerifyEndpoint(string endpointId) {
        if (String.IsNullOrWhiteSpace(endpointId)) return false;
        IEdgeMMDeviceEnumerator enumerator = null;
        IEdgeMMDevice device = null;
        try {
            enumerator = (IEdgeMMDeviceEnumerator)new EdgeMMDeviceEnumeratorClass();
            device = enumerator.GetDevice(endpointId);
            return device.GetState() == 1 &&
                   String.Equals(device.GetId(), endpointId, StringComparison.OrdinalIgnoreCase);
        } finally {
            if (device != null) Marshal.ReleaseComObject(device);
            if (enumerator != null) Marshal.ReleaseComObject(enumerator);
        }
    }

    private static void WriteAscii(BinaryWriter writer, string text) {
        writer.Write(Encoding.ASCII.GetBytes(text));
    }

    private static void WriteHeader(BinaryWriter writer, byte[] formatBytes,
                                    long dataBytes) {
        if (dataBytes < 0 || dataBytes > MAX_BYTES) throw new InvalidDataException("WAV size limit");
        int pad = formatBytes.Length & 1;
        long riffSize = 4L + 8L + formatBytes.Length + pad + 8L + dataBytes;
        if (riffSize > uint.MaxValue) throw new InvalidDataException("RIFF size limit");
        writer.BaseStream.Position = 0;
        WriteAscii(writer, "RIFF"); writer.Write((uint)riffSize); WriteAscii(writer, "WAVE");
        WriteAscii(writer, "fmt "); writer.Write((uint)formatBytes.Length);
        writer.Write(formatBytes);
        if (pad != 0) writer.Write((byte)0);
        WriteAscii(writer, "data"); writer.Write((uint)dataBytes);
    }

    public static EdgeWasapiResult Record(string endpointId, int seconds,
                                          string wavPath, string packetCsvPath) {
        if (String.IsNullOrWhiteSpace(endpointId) || seconds < 2 || seconds > 30 ||
            String.IsNullOrWhiteSpace(wavPath) || String.IsNullOrWhiteSpace(packetCsvPath) ||
            !Path.IsPathRooted(wavPath) || !Path.IsPathRooted(packetCsvPath) ||
            String.Equals(wavPath, packetCsvPath, StringComparison.OrdinalIgnoreCase))
            throw new ArgumentException("invalid bounded WASAPI capture request");

        IEdgeMMDeviceEnumerator enumerator = null;
        IEdgeMMDevice device = null;
        IEdgeAudioClient client = null;
        IEdgeCaptureClient capture = null;
        IntPtr mixFormat = IntPtr.Zero;
        bool started = false;
        try {
            enumerator = (IEdgeMMDeviceEnumerator)new EdgeMMDeviceEnumeratorClass();
            device = enumerator.GetDevice(endpointId);
            if (device.GetState() != 1) throw new InvalidOperationException("capture endpoint inactive");
            Guid clientId = new Guid("1CB9AD4C-DBFA-4c32-B178-C2F568A703B2");
            client = (IEdgeAudioClient)device.Activate(ref clientId, CLSCTX_ALL, IntPtr.Zero);
            mixFormat = client.GetMixFormat();
            if (mixFormat == IntPtr.Zero) throw new InvalidDataException("missing mix format");
            int formatTag = (ushort)Marshal.ReadInt16(mixFormat, 0);
            int channels = (ushort)Marshal.ReadInt16(mixFormat, 2);
            int rate = Marshal.ReadInt32(mixFormat, 4);
            int bytesPerSecond = Marshal.ReadInt32(mixFormat, 8);
            int align = (ushort)Marshal.ReadInt16(mixFormat, 12);
            int bits = (ushort)Marshal.ReadInt16(mixFormat, 14);
            int extra = (ushort)Marshal.ReadInt16(mixFormat, 16);
            if ((formatTag != 1 && formatTag != 3 && formatTag != 0xfffe) ||
                channels != 2 || (rate != 44100 && rate != 48000 && rate != 96000) ||
                align < 4 || align > 16 || bytesPerSecond != rate * align ||
                (bits != 16 && bits != 24 && bits != 32) || extra > 40 ||
                (formatTag == 0xfffe && extra < 22))
                throw new InvalidDataException("unexpected two-channel mix format");
            byte[] formatBytes = new byte[18 + extra];
            Marshal.Copy(mixFormat, formatBytes, 0, formatBytes.Length);
            // Shared mode; this is deliberately a separate API control, not a
            // claim to bypass the Windows engine or endpoint effects.
            client.Initialize(0, 0, 10000000, 0, mixFormat, IntPtr.Zero);
            Guid captureId = new Guid("C8ADBD64-E71E-48a0-A4DE-185C395CD317");
            capture = (IEdgeCaptureClient)client.GetService(ref captureId);

            var result = new EdgeWasapiResult {
                SampleRateHz = rate, Channels = channels, BitsPerSample = bits,
                BlockAlign = align, FormatTag = formatTag
            };
            using (var wav = new FileStream(wavPath, FileMode.CreateNew, FileAccess.ReadWrite,
                                            FileShare.Read))
            using (var writer = new BinaryWriter(wav, Encoding.ASCII, true))
            using (var csv = new StreamWriter(new FileStream(packetCsvPath, FileMode.CreateNew,
                                                             FileAccess.Write, FileShare.Read),
                                              Encoding.ASCII)) {
                csv.WriteLine("first_frame,frames,device_position,qpc_100ns,flags");
                WriteHeader(writer, formatBytes, 0);
                writer.Flush();
                client.Start(); started = true;
                var elapsed = Stopwatch.StartNew();
                while (elapsed.Elapsed.TotalSeconds < seconds) {
                    uint next = capture.GetNextPacketSize();
                    if (next == 0) { Thread.Sleep(2); continue; }
                    if (next > (uint)(rate * 2))
                        throw new InvalidDataException("unbounded WASAPI packet");
                    IntPtr data; uint frames, flags; ulong devicePos, qpc;
                    capture.GetBuffer(out data, out frames, out flags, out devicePos, out qpc);
                    try {
                        if (frames != next || frames == 0)
                            throw new InvalidDataException("WASAPI packet size changed");
                        int count = checked((int)(frames * (uint)align));
                        if (result.Frames * align + count > MAX_BYTES)
                            throw new InvalidDataException("WAV size limit");
                        byte[] bytes = new byte[count];
                        if ((flags & SILENT) == 0) {
                            if (data == IntPtr.Zero) throw new InvalidDataException("null packet data");
                            Marshal.Copy(data, bytes, 0, count);
                        }
                        writer.Write(bytes);
                        csv.WriteLine(String.Format(System.Globalization.CultureInfo.InvariantCulture,
                            "{0},{1},{2},{3},{4}", result.Frames, frames, devicePos, qpc, flags));
                        result.Frames += frames;
                        result.Packets++;
                        if ((flags & DATA_DISCONTINUITY) != 0) result.DiscontinuityPackets++;
                        if ((flags & TIMESTAMP_ERROR) != 0) result.TimestampErrorPackets++;
                        if ((flags & SILENT) != 0) result.SilentPackets++;
                    } finally {
                        capture.ReleaseBuffer(frames);
                    }
                    if (result.Packets > 10000)
                        throw new InvalidDataException("packet count limit");
                    // Make capture arming observable without forcing a flush
                    // on every 10 ms packet in the timing control.
                    if (result.Packets % 10 == 0) writer.Flush();
                }
                client.Stop(); started = false;
                result.DurationMilliseconds = elapsed.ElapsedMilliseconds;
                if (result.Frames < rate * (seconds - 1L) ||
                    result.Frames > rate * (seconds + 1L))
                    throw new InvalidDataException("captured duration outside bound");
                WriteHeader(writer, formatBytes, result.Frames * align);
                writer.Flush(); csv.Flush();
                return result;
            }
        } finally {
            if (started && client != null) {
                try { client.Stop(); } catch { }
            }
            if (mixFormat != IntPtr.Zero) Marshal.FreeCoTaskMem(mixFormat);
            if (capture != null) Marshal.ReleaseComObject(capture);
            if (client != null) Marshal.ReleaseComObject(client);
            if (device != null) Marshal.ReleaseComObject(device);
            if (enumerator != null) Marshal.ReleaseComObject(enumerator);
        }
    }
}

# Earlier sender paths

The shipped FE24 design follows the LinuxAudio sender. These earlier
paths isolated different delays and failure modes. The numbers apply
to the named binary, recorder, probe and conditions in each comparison.

## vDS audio component

One November 10 physical comparison tested an isolated audio writer
through the built-in Deck Bluetooth radio. All three arms discarded
stale PipeWire PCM before playing a 16-second nonperiodic signal.
The middle arm also kept each local write on a schedule anchored to the
previous deadline.

| Arm | Maximum sampled input queue | Edge minus Deck median | Settled 20 ms low-energy candidates |
|---|---:|---:|---:|
| Drain only, opening | 40,960 bytes | 149.521 ms | 2 |
| Drain plus phase pacing | 2,048 bytes | 77.604 ms | 0 |
| Drain only, closing | 45,056 bytes | 162.104 ms | 3 |

The lag drifted in the two drain-only arms. Their medians describe
those captures and cannot serve as stable baselines. The paired host
monitors were sample-aligned in all three arms. That helped rule out
relative timing before that monitor. The rig still included the
controller and the analog measurement chain, so the result could not
attribute the full remaining delay to any one stage.

Later tries showed why scheduling counters and jack recordings need to
be reported together. One run was rejected by the predeclared
zero-reanchor criterion even though the saved waveform remained smooth
through the scored interval. The short component trials leave full
vDS integration, input, stereo, mic and reconnect open.
[Archived pacing policy](archive/README.md#vds-feed-pacing)
· [Full vDS lifecycle experiments](VDS-LIFECYCLE.md)

## The first integrated Neo service

An earlier FE48 trial used the Deck microphones with a headset placed
over them. Its offsets include that acoustic path. The portable graph
and feeder controls document how the later runner verified its links
before releasing the probe. [Early Neo measurements](NEO-EARLY-MEASUREMENTS.md)

A forward and reverse acoustic comparison also tested FE48 against
FE255. Its validity gate and the failed reverse arm are preserved with
the aggregate checks. [Neo FE comparisons](NEO-FE-COMPARISONS.md)

The integration work added an exclusive writer lease, a supervised child
and a user-level audio output. In source-only checks, a fabricated
cgroup and disposable processes exercised checks for late exits,
retained leases and PID reuse. Those checks established behavior in
the fixture and left real service delegation and HID ownership to
separate device checks.

The November 11 first install did expose an output. Neither its
targeted Edge run nor its Deck-only reference had enough analog
signal to pass validation. Later that day, simultaneous recordings
showed both host monitor channels matched the full source, and the
Edge followed the wired jack by **52.404 ms median** across 23 matched
windows. The run used Neo FE48 and a 10 ms host buffer. It had no
post-startup low-energy flags in the screened interval.

A separate 24-second Edge-left continuity check found no 5 ms or 20 ms
low-energy flags in the analyzed portions. Synthetic cuts in copies of the
capture showed the limits of the analysis. A selected 5 ms cut was
detected by the finer screen, while a selected 1 ms cut and a polarity
inversion went undetected. These controls explain the choice to report
observed coverage and detector limits explicitly.

### Reconnect, stream routing and output readiness

After an intentional Bluetooth disconnect, one Fingerbot press restored
the selected Edge and its Neo output while the service stayed active.
The Deck's default output stayed unchanged. No app was attached before
the disconnect. A separate 12-second left-jack capture after a reported
reconnect measured **45.760 ms median** over the Deck jack across 23 of
23 matched half-second windows, using FE48 and a 10 ms host buffer. The
post-startup screen found no 5 ms or 20 ms attenuation candidates. This
covers a short playback interval on one channel. App migration, real
game input, stereo and the microphone were outside that check.

On an isolated PipeWire and Pulse graph, replacing a null sink with one
of the same name did not make every stream return. A manually moved app
stayed on fallback. One with an explicit target or following the default
returned to the recreated Edge sink. A later manual alternate choice
stayed selected. Two matching lab runs also showed that a proposed
restore action could overwrite a user move made after its final check.
The [archived decision fixture](archive/README.md#neo-route-restore-decision)
covers the sampled decision. It does not reproduce that timing race.

A separate isolated audio-server restart left the actual Neo process
alive without its output, although a new control sink worked. The third
run corrected the fake HID socket path and reproduced the result. Process
liveness alone was insufficient to establish output readiness in that
test. The graph had no host audio devices or physical controller.
An uninstalled watchdog later re-created the output in one corrected
isolated run after reaping the prior writer. The fixture recreated and
selected the fallback itself. This tested output recreation. Its lookup
still relied on the sink name, and persistent listing errors could delay
recovery indefinitely.

## Generated decoded audio across LinuxAudio, Neo and vDS

On November 9, an independent rerun recorded six generated-signal
cases, with an ordinary run and a deliberate loss run for each sender.
LinuxAudio and Neo used research senders with fake peers. The vDS
case exercised only its protocol handler. The graphs shared the probe
and analyzer but differed in startup, buffering and output topology.
For each of 24 selected reports, the fixture supplied 512 zero PCM
frames to stand in for its decoded audio and preserve the test clock.

| Software fixture | Matched windows per channel in ordinary run | Flagged interval in the loss run |
|---|---:|---:|
| LinuxAudio | 86/86 | 4.05–4.28 s |
| Neo | 86/86 | 3.69–3.92 s |
| vDS protocol handler | 86/86 | 4.72–4.95 s |

Each case captured 25 seconds at 48 kHz. The ordinary runs preserved
left and right channel identity with zero near-silence flags. Each loss
run flagged both channels. All six had zero underflows in the sampled
bridge counters. The intervals show where the detector found the
deliberately impaired signal in each recording. An artificial 480-to-512
frame adapter and different graph starts prevent using those positions
to compare device latency. The detector's broad acceptance interval
could also flag an unrelated mute. [Run provenance](index.json)

### Replay the generated summary checks

The independent graph rerun used wrapper revision `1f15996`. The
archived [wrapper](archive/analysis/three-decoded-bridge-comparison/compare.py)
is the later `7689e16` version. Its parser rejects inconsistent pipe
accounting, refuses zero-duration intervals as evidence of loss, and
marks excessively nested output inconclusive. Historical mocked controls
also check timeout and nonzero-exit reporting. They use the Python
standard library and do not start audio graphs.

```sh
python3 -I -B -m unittest discover -s research/archive/analysis/three-decoded-bridge-comparison -p test_compare.py
```

Re-running all six graphs requires the original fixture runners and
their local build images. The archived parser checks exercise generated
summaries, while the table records the earlier complete graph rerun.

## Experimental LinuxAudio between two Neo controls

On November 11, three captures played the same known waveform through
the Edge and Deck jacks, with 12 active seconds in each arm. The Neo
controls used FE48 and requested a 10 ms host buffer. The middle arm
used the experimental LinuxAudio FE32 service. The sender settings and
requested headphone volumes differed.

| Arm | Edge minus Deck median | 5th–95th percentile | Matched windows | Edge relative to Deck RMS |
|---|---:|---:|---:|---:|
| Neo, opening | 46.508 ms | 46.465–46.684 ms | 23/23 | +0.67 dB |
| Experimental LinuxAudio | 30.964 ms | 24.132–38.776 ms | 22/23 | −4.34 dB |
| Neo, closing | 45.510 ms | 45.059–46.227 ms | 23/23 | +0.67 dB |

The FE32 recording had shifts of −6.76 ms and +14.54 ms between
adjacent matches. The short energy screen flagged 153 overlapping 5 ms
slices. A follow-up recovered 71 source fragments at a different lag,
found 23 slices still low within their bounded arrival intervals, and
left 59 unresolved. Timing shifts can move a fragment outside the
detector's predicted arrival, and lower output reduces the margin
above noise. The bracket measured analog output and the recorder's
packet timeline. The cause of the timing shifts remains unresolved.
[Run provenance](index.json)

## Early LinuxAudio FE32 and FE48 comparison

On November 10, the same LinuxAudio sender ran FE32, then FE48, then
FE32 again. Each arm played the same nonrepeating signal for 20 active
seconds with headphone volume request 64 and PipeWire request
`512/48000`. Windows DirectShow recorded the left output of each jack,
with Edge on its left channel and Deck on its right. A simultaneous Deck
recording checked both PipeWire sink monitors before the Bluetooth sender.

| Arm | Edge minus Deck median | p05–p95 | Host sink-monitor median difference |
|---|---:|---:|---:|
| FE32, opening | 36.823 ms | 35.191–37.582 ms | 0.000 ms |
| FE48 | 58.219 ms | 56.524–59.041 ms | 0.000 ms |
| FE32, closing | 36.240 ms | 34.710–36.895 ms | 0.000 ms |

FE48 arrived 21.40 and 21.98 ms later relative to the Deck jack than
the two FE32 runs. All three had 82 overlapping half-second matches and
39 nonoverlapping matches to the original source. The energy screen
flagged zero severe 5 ms or 20 ms slices in each arm. All three also
shifted about 2–3 ms earlier over their active intervals. An earlier
FE32 capture showed a separate 12.77 ms Edge-branch timing step, and
one earlier long capture was excluded after its host monitor timed out.
This comparison supports a setting-associated delay change after the
host monitors. It leaves physical reliability, absolute latency and
the timing contribution of individual downstream components open.
[Run provenance](index.json)

### Generate the original probe and replay the analysis

The archived [generator](archive/analysis/linuxaudio-fe-continuous/source.py)
keeps the deterministic PCM and uses a caller-chosen private working
directory. The original was a 24-second stereo PCM16 WAV at 48 kHz,
with 20 seconds of left-channel signal and two seconds of silence at
each end. Its complete WAV SHA-256 was
`8455bf1d825d15ef8f8de20333a544ed653698d288ed3a3f1ae70d84a4913da4`.

```sh
fe_checkout=$(pwd -P)
fe_archive="$fe_checkout/research/archive"
fe_probe_dir=$(mktemp -d "$fe_checkout/fe32-fe48.XXXXXX")
(cd "$fe_probe_dir" && python3 -I -B "$fe_archive/analysis/linuxaudio-fe-continuous/source.py" generate "$fe_probe_dir/probe.wav")
sha256sum "$fe_probe_dir/probe.wav"
```

The archived [source-lineage analyzer](archive/analysis/linuxaudio-fe-continuous/analyze.py)
and [paired analog estimator](archive/analysis/windows-b-fanout/b_analyze.py)
use Python and NumPy. Start both recorders before playing the probe once.
The analyzer expects a 29.5–30-second, 48 kHz paired analog WAV with
Windows right wired to the Deck jack, and the matching host-monitor WAV
with Deck left and Edge right. Start the probe within five seconds of
starting the analog recorder so the source is within the search window.
The original recordings remain private. The commands below analyze
compatible saved inputs and the generator allows repeating the probe.

```sh
python3 -I -B "$fe_archive/analysis/linuxaudio-fe-continuous/analyze.py" "$fe_probe_dir/probe.wav" analog.wav host.wav
python3 -I -B "$fe_archive/analysis/windows-b-fanout/b_analyze.py" --deck-channel right analog.wav
```

## Early LinuxAudio FE28 and FE30 comparison

On November 10, five paired captures used the same LinuxAudio sender
executable and changed only the requested fifth audio-control byte. Each
arm played 12 seconds of active signal. Windows Line In captured one
channel from each jack at 44.1 kHz, with Edge on the left and Deck on
the right. The sender requested `512/48000` in PipeWire. All five arms
matched 23 of 23 half-second windows, and their host capture matched the
active source exactly.

| Arm | Edge minus Deck median | p05–p95 | Flagged 5 ms / 20 ms windows |
|---|---:|---:|---:|
| FE32, opening | 36.927 ms | 35.303–37.143 ms | 26 / 1 |
| FE28 | 23.991 ms | 23.855–24.150 ms | 75 / 6 |
| FE32, middle | 38.027 ms | 37.388–38.322 ms | 0 / 0 |
| FE30 | 24.399 ms | 24.172–24.422 ms | 70 / 1 |
| FE32, closing | 36.950 ms | 36.269–37.324 ms | 0 / 0 |

FE28 and FE30 arrived about 12–14 ms sooner relative to the Deck jack
than their adjacent FE32 controls. Both also raised more short-window
energy flags. These windows overlap and can flag the same event. In a
follow-up analysis of the 70 FE30 flags, 19 remained low-energy near
their predicted arrival, 11 matched the expected audio at another lag,
and 40 remained uncertain. Those counts cannot establish how many cuts a
listener would hear or which part of the chain caused the difference.
[Run provenance](index.json)

### What changed in the sender

The stock sender put `0x40` in all five audio-control slots of its
extended `0x36` report. The research sender kept the first four at
`0x40` and set `pkt[9]` to the selected FE value before calculating
the CRC. The `0xFE` mask at `pkt[4]` stayed fixed. The controller's
interpretation of `pkt[9]` remains unknown.

The research build also moved resampling, Opus encoding and HID writes
out of the PipeWire callback into a worker. It selected the Bluetooth
Edge by device identity and used volume-only controller setup for these
runs. Stock and research both used 512 input frames, 480 encoded stereo
samples per channel and a requested 160 kb/s Opus CBR stream. The
five-arm test held the research build constant, so it measures the
effect of the byte setting within that build. It supplies no independent
timing estimate for moving work off the PipeWire callback.
[Pinned upstream source](../docs/UPSTREAM.md) · [Run provenance](index.json)

### Resident Evil 4 on the same FE30 executable

On November 12, the matching executable routed two Resident Evil 4
streams to its temporary FE30 sink. The second observed game session
ran for about 5 minutes 48 seconds. During it, Linux recorded Edge
button and axis events. The player reported no perceived problem
with FE30. The game trial had no simultaneous jack capture or independent
check that the game acted on each input. The 24.399 ms median belongs to
the bench run above. Later sessions could leave this FE30 build's jack
near its quiet floor, as the following control shows.
[Run provenance](index.json)

## Upstream with a single control-byte change

### A running sender with a quiet jack

On November 12 the patched FE30 sender consumed the same signal as a
working Neo control. Both host monitor channels measured about
−22.8 dBFS in all three arms. Windows Line In received the Deck jack
in each arm and received the Edge jack only during Neo playback.

| Arm | Edge jack | Deck jack |
|---|---:|---:|
| FE30, opening | −76.4 dBFS | −45.1 dBFS |
| Neo V0 | −36.4 dBFS | −45.1 dBFS |
| FE30, closing | −76.8 dBFS | −45.1 dBFS |

The FE30 readings were near the Edge quiet floor. Both FE30 arms
failed the analog signal check, so neither supplies a latency estimate.
An earlier FE30 result with valid audio belongs to a different session.

Two isolated changes also left the Edge at its quiet floor. The first
changed the initial `0x31` report to request the stereo jack and mic
mute while keeping the `0x36` payload. The second added audio-route
validity to the repeated nested state while preserving the new setup
report. A fake writer verified the intended report differences and
checksums. Both physical runs still measured about −76.6 dBFS on the
Edge in their middle window, with the Deck branch at −45.1 dBFS.
The tests narrow those individual changes. Initial controller state
and other packet fields remain possible explanations.
[Reconstruct the FE30 source variants](archive/README.md#older-fe30-headset-route-variants)

### An audible stock-sender control

The November 12 stock bracket used upstream LinuxAudio adapted only
to identify the Edge as its control. The middle arm also set the fifth
audio-control byte in extended report `0x36` to 30. The stock controls
left all five bytes at 64. This value is a report setting whose
firmware meaning remains open.

| Arm | Edge minus Deck median | Matched analog windows | 20 ms low-energy candidates |
|---|---:|---:|---:|
| Stock Edge, opening | 65.465 ms | 23/23 | 0 |
| Stock Edge, fifth byte 30 | 23.719 ms | 22/23 | 4 |
| Stock Edge, closing | 55.578 ms | 23/23 | 0 |

Each arm had 12 seconds of active signal. The opening control preceded
the candidate by about 14 minutes. The closing control followed
immediately. The faster candidate left one startup window unmatched
and had low-energy candidates after startup. Both host monitors
matched throughout the measured arms. This evidence supported trying
the shorter delay again, with continuity as a separate requirement.
The later FE24 used compact report `0x34` and its own scheduling,
feedback and startup behavior. [Recreate the baseline C](archive/README.md#stock-linuxaudio-baselines)

### Neighboring values and shared source interruptions

Two more brackets used the same physical jacks and recorded 12 seconds of
active audio per arm. The candidates changed only `pkt[9]` in the
PID-only stock build. The historical fake-write checks verified unchanged
controller setup, the other four control slots, the jack audio tag and
the packet CRC. The analog scorer checked against the known stimulus.
A separate host monitor captured both branches before the hardware output.

| Order | Fifth byte in each arm | Edge minus Deck medians, in order | What the controls showed |
|---|---|---|---|
| First bracket | 64 → 48 → 40 → 64 | 54.898 → 44.921 → 40.454 → 69.161 ms | The 64 controls differed by 14.263 ms. The 48 arm missed one analog source window and both host monitors showed the same 256-sample source offset change. The 40 arm matched all 23 analog windows. |
| Second bracket | 40 → 35 → 32 → 40 | 34.467 → 34.059 → 23.628 → 33.175 ms | The 35 arm landed between the two controls. The 32 arm had 29 flagged 5 ms slices and a shared host offset change of 2,304 samples. |

The first bracket flagged zero severe low-energy slices at either 5 ms
or 20 ms. The second flagged zero at 20 ms. In the 32 arm all 23 analog
windows matched, but accepted host windows included an early-to-late
offset shift in both channels. The host and analog timelines could not
locate that disruption within the flagged slices. The fastest reading
therefore left the cause of the low-energy flags open.
[FE32 host offset example](examples/stock-slot32-host-offsets.json)

The slot-30 follow-up aligned four flagged 20 ms intervals to the same
segment of the input probe. At all four, the generated source, both
host monitors and the Deck jack remained active while the recorded Edge
branch dropped 17–35 dB below the Deck. That rules out a common silent
stimulus for those intervals. It leaves the sender, radio, controller
output, cable and Windows input as possible origins. Overlapping detector
windows can flag the same event, and this short run supplies no
endurance or listening result. [Run provenance](index.json)

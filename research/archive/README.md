# Historical research source

The code here preserves a reviewed snapshot of earlier experiments with
their original relative layout. The [run index](../index.json) records
the original source revisions and Git blob IDs. The player uses its
own service and current recorder.

The [recovered sender source snapshots](senders/README.md) include the
experimental compact build and the exact C for the three timed recipes.

## Rhythm tap v4

The [prototype and synthetic fixture](analysis/rhythm-tap-v4/README.md)
come from the November 10 tempo-label correction. The companion
`observer.py` is pinned to the same revision because later research
changed that observer. The Python source uses `evdev` on x86-64 Linux.
It requires read permission for the matched controller's evdev node.
Run it from this archive directory. Replace `eventN` with the current
Bluetooth Edge input node and choose a new private output file.

```sh
state_dir="${XDG_STATE_HOME:-$HOME/.local/state}/edge-rhythm"
install -d -m 700 "$state_dir"
python3 -B analysis/rhythm-tap-v4/serve.py --event eventN \
  --port 8797 --output "$state_dir/session.jsonl"
```

Open <http://127.0.0.1:8797/> and select the output independently in
SteamOS. Only the round aggregates are saved. The source snapshot can
reproduce the measurement procedure. Matching the old Neo results also
requires that exact old sender and output configuration. This release
does not claim to reproduce those results on current SteamOS.
[Results and interpretation](../MEASUREMENT-HISTORY.md#listening-and-tapping)

## vDS feed pacing

The [feed policy](analysis/vds-feed-freshness-lab/feed_freshness.hh)
and [local pipe fixture](analysis/vds-feed-freshness-lab/test_policy.cpp)
show the bounded startup drain and nominal 10,667 µs write schedule.
The pair can be compiled by itself with a C++17 compiler on Linux.
It uses a local pipe and clock values. The full writer also requires
the historical vDS generator, Opus and the B rig.
[Physical comparison](../ALTERNATE-PATHS.md#vds-audio-component)

## vDS ownership rehearsal

The archived [rollback model](analysis/full-vds-b-safety-gate/dry_run.py)
and [lease primitive](analysis/vds-pilot-lease/lease.py) preserve two
independent offline checks. These commands use generated resources and
disposable directories. They require Python 3.10 or later on Linux.

```sh
python3 -I -B research/archive/analysis/full-vds-b-safety-gate/test_dry_run.py
python3 -I -B research/archive/analysis/vds-pilot-lease/test_lease.py
```

The rollback model's real-source preflight still names private or
separately staged historical inputs. Its included controls supply generated
values for that check. The lease controls use two local processes and do
not manage the installed service. [Historical scope and results](../VDS-LIFECYCLE.md#cleanup-and-the-bluetooth-handoff)

## vDS combined queue timing

The [queue-timing generator](analysis/vds-combined-queue-age/prepare.py)
takes the combined candidate's uninstrumented `vdsd.cc` and an output
path for the transformed file. The expected input SHA-256 is
`f2bb54ca264c5ccc2be9d52752c5537e11d67532fbf5f211ef34661dc025fdc0`.
The historical target had SHA-256
`3a0ed826670c63de832593d47d1929bc3b114616ce5e2476e30bb422f0ebaed2`.
The archive includes the [exact uninstrumented input](analysis/vds-daemon-snapshot/src/platform/linux/vdsd.cc)
and its [MIT license](analysis/vds-daemon-snapshot/LICENSE). It comes
from the local combined vDS candidate based on
[hurryman2212/vds at `ec531599`](https://github.com/hurryman2212/vds/tree/ec531599dfdd02e14ce68efd8c0d2dcb439894a5).
The protocol header and implementation in that snapshot credit DS5Dongle.
Its [MIT notice](analysis/vds-daemon-snapshot/DS5DONGLE-LICENSE) is included
verbatim from the [DS5Dongle source](https://github.com/awalol/DS5Dongle/blob/5ecd384bff9e411a633fb8a93793be1ef8c44dad/LICENSE).
Use a fresh destination for the generated source.

```sh
mkdir -p dist/research
vds_source=$(mktemp -d "$PWD/dist/research/vds-queue-timing.XXXXXX")
python3 -I -B research/archive/analysis/vds-combined-queue-age/prepare.py \
  research/archive/analysis/vds-daemon-snapshot/src/platform/linux/vdsd.cc \
  "$vds_source/vdsd.cc"
sha256sum "$vds_source/vdsd.cc"
```

The source transformation needs only these two files and Python.
The archive also includes the rest of the pinned source inputs for the
generated queue and packet-byte checks. The portable replay compares
the bytes accepted by fake sockets under instrumentation on and off.
The separate historical guest also required a kernel module and a pinned
guest environment.
[Fake-socket replay](analysis/vds-combined-queue-age/README.md)
[Instrumentation methods and limits](../VDS-LIFECYCLE.md#full-daemon-queue-timing)

## Neo route restore decision

The [pure decision function](analysis/v0-pulse-restore/decision.py) is an
uninstalled prototype. These generated controls check stream identity
and snapshot choices using Python's standard library.

```sh
python3 -I -B research/archive/analysis/v0-pulse-restore/test_decision.py -v
```

The helper does not move a stream. The full isolated graph used a separate
container and is not reproduced by this fixture.
[Observed routing and limits](../ALTERNATE-PATHS.md#reconnect-stream-routing-and-output-readiness)

## Inline device magnitude audit

The original [comparison](analysis/b-isolator-calibration/compare.py)
uses the known source to align active excerpts in two Deck-only stereo
WAVs. It rejects mismatched input hashes. The historical audio files
remain private. The generated controls exercise the same comparison
without those files using Python and NumPy.

```sh
python3 -B -m unittest discover -s research/archive/analysis/b-isolator-calibration
```

[Magnitude results and timing limits](../RIG-CALIBRATION.md#the-fixed-offset-remains-unmeasured)

## Timing under capture noise

The original [probe checker](analysis/windows-b-noise-resilient/probe.py)
uses NumPy and the archived [branch diagnostics](analysis/windows-b-fanout/b_diagnostics.py).
Provide the source as 16 seconds of stereo PCM16 at 48 kHz, with the probe
on left and two silent seconds at each end. Give it paired 48 kHz captures
of that source with the Edge on Windows left and Deck on right.

```sh
python3 -I -B research/archive/analysis/windows-b-noise-resilient/probe.py \
  --source source.wav capture-a.wav capture-b.wav
```

The original WAVs remain private. The checker reports raw and filtered
matches and a reversed-source control. [Historical interpretation](../RIG-CALIBRATION.md#timing-in-captures-rejected-for-noise)

## First paired WASAPI source check

The original [NumPy checker](analysis/windows-wasapi-independent/independent_pair.py)
reads native float stereo WAV and cross-checks the source and host
monitor. Its top-level command expects the original run's lengths and
channel map. The captured inputs remain private. The generated checks
exercise the matching and shared-insertion method without those inputs.

```sh
python3 -B research/archive/analysis/windows-wasapi-independent/test_independent_pair.py
```

[Observed analog and host results](../RIG-CALIBRATION.md#a-shared-gap-can-cancel-from-relative-timing)

## Generated microphone tone reports

The [optional sender's original tone fixture](analysis/fe24-optional-features/mic_fixture.c)
builds a device-free 1 kHz test stream using Opus and zlib. It writes 100
synthetic 78-byte reports to stdout. It opens no audio or controller devices.
The historical private PipeWire harness used this input with a fake writer
and a local recording client. The fixture itself does not run that harness.

```sh
mkdir -p dist/research
cc research/archive/analysis/fe24-optional-features/mic_fixture.c \
  -o dist/research/mic-fixture $(pkg-config --cflags --libs opus zlib) -lm
dist/research/mic-fixture > dist/research/generated-mic-reports.bin
```

[Synthetic and physical results](../OPTIONAL-AUDIO.md#microphone-output-and-coexistence)

## Stock LinuxAudio baselines

From the fork's source checkout or extracted release package, use the
unchanged upstream `src/ds5_membrane_sink.c`. Its Git blob is
`b43fae7a5b161b7b2e5dd6604640414abaee6ff6`. These commands generate the
PID-only control and the historical control-slot variants. The script checks both the source
and the generated file against the historical digests.

```sh
mkdir -p dist/research
python3 -B research/methods/stock_edge.py stock-edge \
  src/ds5_membrane_sink.c dist/research/stock-edge.c
python3 -B research/methods/stock_edge.py slot30 \
  src/ds5_membrane_sink.c dist/research/stock-edge-slot30.c
for value in 32 35 40 48; do
  python3 -B research/methods/stock_edge.py "slot$value" \
    src/ds5_membrane_sink.c "dist/research/stock-edge-slot$value.c"
done
```

The historical builds used GCC with PipeWire, Opus and zlib development
headers, `-O2 -Wall -Wextra`, `-lm` and `-pthread`. Binary
identity depends on the exact toolchain. The measurements used these
sources to compare one byte at a time. [Single-slot comparison](../ALTERNATE-PATHS.md#upstream-with-a-single-control-byte-change) ·
[Neighboring values](../ALTERNATE-PATHS.md#neighboring-values-and-shared-source-interruptions)

## Older FE30 headset route variants

The [retained FE30 C](senders/fe30-route-baseline.c) is the source used
by the historical report fixture. The [initial-route patch](analysis/fe30-route-control/initial-route.patch)
changes the setup report. The [repeated-state patch](analysis/fe30-nested-validity/repeated-validity.patch)
then adds the route validity bit while keeping that setup. Reconstruct
the variants from the source checkout with `patch`, GCC and the
PipeWire, Opus and zlib development headers.

```sh
archive=research/archive
work=dist/fe30-route-fixture
mkdir -p "$work/base" "$work/initial" "$work/repeated"
cp "$archive/senders/fe30-route-baseline.c" "$work/base/research.c"
patch -o "$work/initial/research.c" "$work/base/research.c" \
  "$archive/analysis/fe30-route-control/initial-route.patch"
patch -o "$work/repeated/research.c" "$work/initial/research.c" \
  "$archive/analysis/fe30-nested-validity/repeated-validity.patch"
sha256sum "$work/base/research.c" "$work/initial/research.c" "$work/repeated/research.c"
```

| File | Historical source SHA-256 |
|---|---|
| Base | `a7ec576c1a67e24eda1cfb31e4c2e96f1a2a95a8f7bb16d127507f7c5a97819d` |
| Initial route | `cca03348d10ec2e9f9b6adf71a4ea1c2c02483d3e971b9bdb221869e45c894ff` |
| Repeated route validity | `46ed0b8c490e22d85ebb3ac167e8240dcae2d4dbac3aaa0246dd604bca213946` |

Compile the fake writer with each of those files as its include. It
intercepts HID writes and supplies placeholder encoder output. Run its
packet checkers on the resulting generated reports.

```sh
for arm in base initial repeated; do
  cc -O2 -DEDGE_RESEARCH_MATCHED_SLOT -Wno-unused-function -I "$work/$arm" \
    "$archive/analysis/fe30-route-control/capture.c" -o "$work/$arm/capture" \
    $(pkg-config --cflags --libs libpipewire-0.3 opus) -lz -lm -lpthread
  EDGE_RESEARCH_CONTROL_SLOT=30 "$work/$arm/capture" > "$work/$arm/reports.hex"
done
python3 -I -B "$archive/analysis/fe30-route-control/check_reports.py" \
  "$work/base/reports.hex" "$work/initial/reports.hex"
python3 -I -B "$archive/analysis/fe30-nested-validity/check_reports.py" \
  "$work/initial/reports.hex" "$work/repeated/reports.hex"
```

This reproduces the packet comparison method. The physical arms used
one-use owners and the original recorder and analog wiring.
[Physical results](../ALTERNATE-PATHS.md#a-running-sender-with-a-quiet-jack)

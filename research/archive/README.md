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

## Stock LinuxAudio baselines

From the fork's source checkout, use the unchanged upstream C that
comes with the fork. These commands generate the PID-only control and
the historical control-slot variant. The script checks both the source
and the generated file against the historical digests.

```sh
mkdir -p dist/research
python3 -B research/methods/stock_edge.py stock-edge \
  src/ds5_membrane_sink.c dist/research/stock-edge.c
python3 -B research/methods/stock_edge.py slot30 \
  src/ds5_membrane_sink.c dist/research/stock-edge-slot30.c
```

The historical builds used GCC with PipeWire, Opus and zlib development
headers, `-O2 -Wall -Wextra`, `-lm` and `-pthread`. Binary
identity depends on the exact toolchain. The [physical comparison](../ALTERNATE-PATHS.md#upstream-with-a-single-control-byte-change)
records what these two generated sources were used to measure.

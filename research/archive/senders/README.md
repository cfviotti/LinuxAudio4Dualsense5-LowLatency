# Recovered sender source snapshots

These generated C files come from reviewed research builds of the upstream
PipeWire and Opus sender at `54c543ad78e17dd957d71051a5950327c09bb499`.
The archived builds modify upstream's sender and date from November 2026.
The source pins were verified against the retained local build pairs. The
original ELF hashes identify measurements and are recorded for comparison.
The release player uses its own build and launcher. [Upstream credit](../../../docs/UPSTREAM.md)

| Exact source | Source SHA-256 | Historical ELF SHA-256 |
|---|---|---|
| [FE30 input to the short-frame generators](fe30-live.c) | `239e74712d2a2d9e1efcb2c4c757acc2a31f77f4588a63fe16effee71f05cef1` | Separate generated builds. [Host and physical controls](../../SHORT-FRAMES.md) |
| [Experimental compact FE0–28](compact-fe0-28.c) | `ed5814be9655ac597e5183e1c6fd452ed2d1dd602fd40ad352b78fa06c3406fa` | `0cf398eff1239162a00308c41c99a7f668d22dee89ccf353111ba197e9e6d6d3` |
| [FE23 timed byte-8 sweep](fe23-byte8-screen.c) | `3208525e0ee7fb31851d87245f587e36caba9a5a75464d5d7067132c4798bf0d` | `489df4bd3768174f162f10ed391ac928da6bebada589a8658a997a05bfb019d6` |
| [FE25 timed phase sweep](fe25-phase-screen.c) | `8f062dffb0e390c1fbe0bc9804fd011a03988c7cef27e5f3151e16d1e7ed81d7` | `0a4ac4c1a898e318d9a8c140c9a4f4f87fbb7ec5cbb85e9ad1f9f9a0c4d8a194` |
| [FE24 private driver before feedback](fe24-private-512.c) | `6f710c2d4b793b791b1f6e07cf9097b6bd219a4127a2a7d3500690efbec92744` | `e9743e85070bc7c2bff33c7aa4487d0e1bfbd8d2da6d35afec112fe8235e884e` |
| [FE24 FE-adjustable lab](fe24-adjustable.c) | `66aa7e2ebc50b5f76e1b414a5d8d655570f93400c4d1be1e8902af76201ff60b` | `0e91b0660df3d66cf02b00159e385826ada3cb36308b382f0d2d3c91a550c957` |
| [FE24 optional playback lab](fe24-playback-features.c) | `20af424da26f98cc05b84ce0c81e8b6f5ecd78d5e234cd844c6ded82331df29f` | `ccc1ce30f3e5e61059bf0ae210ca00bc4e393a8ae60fdb9024d611d6b12e6370` |

The recorded compilation commands for the FE23 timed, FE25 timed and
FE24 private-driver builds used GCC with PipeWire, Opus and zlib, and the
following flags. For example, from the source checkout, substituting the
source filename and creating `dist/research` first:

```sh
gcc -O2 -DEDGE_RESEARCH_MATCHED_SLOT -DRESEARCH_WORKER -DRESEARCH_CHUNK_DIAG \
  -DEDGE_EXPERIMENT_EXACT_RATIO -DEDGE_EXPERIMENT_SETUP_GATE \
  -DEDGE_EXPERIMENT_SETUP_COLLISION_CAS -DEDGE_EXPERIMENT_QUIT_FAIL_EXIT \
  -DEDGE_EXPERIMENT_SIGNAL_QUIT_FAIL_EXIT -DEDGE_LOCAL_PACKET_TELEMETRY \
  research/archive/senders/fe23-byte8-screen.c \
  $(pkg-config --cflags --libs libpipewire-0.3 opus) -lz -lm -lpthread \
  -o dist/research/fe23-byte8-screen
```

The original compile container was local to the Deck. A rebuild with a
different toolchain may produce a different ELF. This archive review
checked source and available historical ELF hashes. Clean reproductions
and playback on a rebuilt sender remain unverified.

## Match the three eight-minute arms

The timed trial kept gain 92, compact report 0x34, byte 8 = 32, low-delay
Opus, 512-frame callbacks, 400 µs phase margin, 250 µs worker polling and
held Classic page scan. Each row covered 480 scored seconds on one shared
stereo ADC. It compares three distinct executables from before the final
byte-65 feedback build.

| FE | Source above | Deck median / p90 | Edge median / p90 | Edge minus Deck | Detected Edge-only clusters |
|---|---|---:|---:|---:|---:|
| 23 | Timed byte-8 sweep | 27.23 / 28.10 ms | 32.04 / 34.21 ms | 4.75 / 6.75 ms | 1 |
| 24 | Experimental compact | 27.83 / 28.62 ms | 32.52 / 34.98 ms | 4.62 / 6.75 ms | 0 |
| 25 | Timed phase sweep | 27.49 / 28.24 ms | 33.79 / 34.98 ms | 6.12 / 7.38 ms | 0 |

All three arms also had one unresolved opening window with a disturbance
on the wired branch. FE23's classified Edge-only event began 352.27 seconds
into the scored interval. The individual readings include the timing
reference of the recorder. The paired difference uses the same capture
clock for both jacks. [Run provenance](../../index.json)

## How the timed candidates were prepared

The phase sweep admitted FE23–28 at 400, 800 and 1,500 µs with byte 8
fixed at 32. Its device-free build verified 3,084 fake HID reports and
all 18 combinations at the executable's settings guard. Compared at
the same input and settings, changing FE changed byte 9 and the CRC.
That generated executable became the FE25 arm above.

The byte-8 sweep added 28, 33 and 34 as alternatives to 32. Its
device-free build verified 12,336 fake reports across two codec modes
and all 72 FE, byte-8 and phase combinations. Against the byte-32,
FE23 reference, steady reports differed at bytes 8 and 9 and the CRC.
The setup report and encoded audio matched. The later timed comparison
used this executable at FE23 with byte 8 set to 32. Both archived
snapshots have the common 512-to-480 conversion and compact report.
The historical source transforms need their original pinned parent
files. [Phase transform](../analysis/fe23-28-phase-screen/prepare.py) ·
[Byte-8 transform](../analysis/fe23-28-byte8-screen/prepare.py)

The timed runner temporarily substituted the exact FE23 or FE25
executable, verified its settings and same-stream startup confirmation,
and restored the existing service afterward. Selecting a similarly
named saved FE value alone would have loaded the common catalog
executable. The first FE24 endurance attempt stopped near 100 seconds
because the former recorder cap was 10,000 packets. The table uses the
later complete 480-second arm. [Original source pins](../../index.json)

### A separate FE25 codec attempt

An eight-second bracket tried to alternate Restricted Low Delay and
Audio mode on one different FE25 executable. The low-delay arm measured
7.62 ms p90 above wired across 6.5 scored seconds. The Audio arm stopped
after 1.39 seconds because the inner collector still required the
low-delay mode. The next two attempts stopped in the opening low-delay
arm before recording a codec result. One later diagnostic identified
the missing admission rule for an eight-second capture. The corrected
loader passed a generated check. These receipts supply no paired
physical result for Audio mode on that build. [Run provenance](../../index.json)

## The historical Gaming Mode output

The tested historical service kept the chosen executable and used
PipeWire stream properties to name its Bluetooth output. This was
exercised on the research Deck and in an isolated graph using 38 saved
sender configurations. The migration guide documents which name and
volume behavior were observed. [Gaming Mode naming evidence](../../../docs/MIGRATION.md#where-the-output-name-came-from)

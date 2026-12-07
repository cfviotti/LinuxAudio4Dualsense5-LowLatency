# Historical picker catalog

The [catalog snapshot](profile-catalog.json) records 43 choices from the
local Deck picker on December 6, 2026. It includes 41 sealed entries and
the two legacy choices, Original and FE38. The read-only inventory matched
each installed executable to its registered SHA-256 and checked its FE
and tuning control files. Original had two executable branches with
separate pins. There are 13 distinct pinned executable hashes altogether.

The snapshot describes saved files. It records the declared report and
requested frame size, which can differ from the frame size observed in
playback. `tuning` contains gain, minimum spacing in milliseconds,
telemetry interval in milliseconds, requested frames, and a low-delay Opus
flag in that order. The stock wrapper's tuning values serve as picker
placeholders. `literal_sender_flags` captures protocol settings assigned
directly in launchers. Runtime values such as the controller jack,
dynamic feature switches, and actual radio state depend on the run.

## Find the exact build

Search [the catalog](profile-catalog.json) by the saved ID or label. Match
the whole executable hash with a measurement, then check the control
files, launch flags, and radio state. A shared hash can correspond to
different FE values or routes. The eight-minute trial also used two
one-off executables outside this menu. [Timed recipes and source hashes](archive/senders/README.md)

| Historical picker choices | Executable hash prefix | Source and release mapping |
|---|---|---|
| Original | `7deb9c25` preferred, `03ddcbaa` fallback | Historical editable sender with a conditional same-sink re-prime executable. [Trace both branches](#trace-the-original-picker-senders) |
| FE38 gameplay | `e281a67d` | Historical phase-paced 0x36 sender and read-only research profile. [Trace the phase/re-prime build](#trace-the-fe38-gameplay-build) |
| FE35 low latency | `9bb06e41` | Historical 0x35 sender with a 60 ms startup quiet interval. The catalog keeps it as a read-only profile. [Reconstruct the sender source](#reconstruct-the-fe35-sender-source) |
| LinuxAudio stock baseline (Edge) | `65660791` | Legacy picker adapter. The later source-documented [upstream control](ALTERNATE-PATHS.md#upstream-with-a-single-control-byte-change) was a separate binary. |
| FE33 compact | `45946318` | Historical upper-range 0x34 sender. [Recover its source and read the paired measurements](#reconstruct-the-fe33-compact-source) |
| FE31 and FE29 compact | `021d0f35` | Two recipes for the same historical 0x34 sender. Use the saved FE to distinguish them. |
| Experimental FE0 through FE28, plus FE26 opt-in hold | `0cf398ef` | Exact [common generated C](archive/senders/compact-fe0-28.c). The FE26 hold was a separate policy. A draft leaves radio controls to the current system. |
| FE24 label candidate | `e8787cf1` | Fixed-width display-name change to the original compact ELF. [Exact transformation and evidence](archive/senders/README.md#reconstruct-the-label-only-fe24-candidate) |
| FE24 fixed 512 | `e9743e85` | Exact [earlier private-driver C](archive/senders/fe24-private-512.c). This predates byte-65 feedback. |
| FE24 feedback 512 | `7a2f3fa6` | Exact [qualified source](../lowlatency/sender/final_fe24.c). Select **Restore tested FE24** for the corresponding release recipe. |
| Final FE24 Lab | `0e91b066` | Exact [historical FE-adjustable C](archive/senders/fe24-adjustable.c). The current compact lab adds settings beyond the earlier FE control. |
| FE24 features jack and speaker | `ccc1ce30` | Exact [historical optional feature C](archive/senders/fe24-playback-features.c). Use the release's optional playback and mic lab to draft the route. |

The compact `FE23` and `FE25` menu entries share `0cf398ef`. The timed trial
used `489df4bd` and `0a4ac4c1` for those FE settings instead. Likewise,
the FE24 in that timed trial was the common experimental sender, before
the final `7a2f3fa6` feedback build. [Timing history](HISTORY.md#3-lower-delay-and-game-callback-isolation)

## Trace the FE38 gameplay build

The FE38 picker bundle records recipe `phase36` and executable SHA-256
`e281a67d2b2b1af3e528152bdd96a34731b33403dbe09f7ce2086ce9fea9a13e`.
This matches both its retained sender and the earlier experimental ELF
used in the physical phase/re-prime trials. The ELF records GCC 16.2.1
and a source file named `candidate.c`. The FE38 profile used the
398-byte `0x36` report, 512-frame callbacks and a 400 µs phase margin.

The original combined generator applies the phase pacer and same-sink
re-prime to the pinned [FE30 C input](archive/senders/fe30-live.c). The
archive preserves the exact generator files, fixture runner and both
fake-writer sources. The code below supplies checkout paths to generate
the closed `candidate.c` used by the fixture, with its early exit intact.

```sh
mkdir -p dist/research
fe38_source=$(mktemp -d "$PWD/dist/research/fe38-source.XXXXXX")
python3 -I -B research/archive/analysis/linuxaudio-phase-reprime-offline/prepare.py \
  research/archive/senders/fe30-live.c "$fe38_source/candidate.c"
```

The historical physical recipe calls for removing the generator's
single offline exit and compiling `candidate.c` with the archived flags
in the recorded compiler image. Confirming that physical build still
requires the original edited `candidate.c` and its build receipt, or a
rebuild matching the picker ELF hash. [Original fixture runner](archive/analysis/linuxaudio-phase-reprime-offline/run.sh) · [Git provenance](index.json)

## Trace the Original picker senders

Both retained Original senders match the executable hashes in the
catalog and record GCC 16.2.1. The preferred executable is
`7deb9c25…` with compilation unit `candidate.c`. The fallback is
`03ddcbaa…` with compilation unit `fe30-live.c`. The fallback
records the same source filename as an earlier, different executable.
The filename alone cannot tie the fallback to the archived source bytes.

The [same-sink re-prime generator](archive/analysis/linuxaudio-reprime-offline/prepare.py)
uses the [pinned FE30 input](archive/senders/fe30-live.c). Its
[original runner](archive/analysis/linuxaudio-reprime-offline/run.sh)
compiles a simulated sender and checks that the pause drops stale PCM
without changing the sink, handle or sequence counters. The historical
fixture recorded two successful resumes after deliberate pauses of about
62 ms. It measures host behavior under generated input.

The physical build recipe uses the same compilation flags with
`candidate.c` as the compilation unit and its fixture-only early exit
removed. The exact edited production file and a matching build receipt
remain open for the preferred branch. The fallback also needs a source
receipt or a matching rebuild. [Full executable hashes and source pins](index.json)

## Reconstruct the FE33 compact source

The FE33 catalog sender matches the original upper-range trial ELF,
SHA-256 `459463189d3eb10a29c83e0d0060b757e49b1de74ebe387a5d3873809f885868`.
The original [runner](archive/analysis/linuxaudio-neo34-offline/run.sh)
builds that guarded trial from the pinned FE30 input. Its closed fixture
checked 9,252 simulated writes across FE28–36, two codec settings and two
report lengths. It verified CRCs, counter wraps and the bytes common to
both formats.

The code below produces the generated trial source in a fresh directory.
The original runner uses a pinned local compiler image, which is outside
this archive. Comparing a fresh build against the retained ELF remains
open.

```sh
mkdir -p dist/research
fe33_source=$(mktemp -d "$PWD/dist/research/fe33-source.XXXXXX")
python3 -I -B research/archive/analysis/linuxaudio-neo34-offline/prepare.py \
  research/archive/senders/fe30-live.c "$fe33_source/trial.c" --isolated-trial
```

The FE33 270-byte `0x34` sender used observed 512-frame callbacks and
a 400 µs pacing margin. One 30-second run measured 16.38 ms median and
17.62 ms p90 over wired, with 239 matched windows and zero detected cuts.
A fresh start retained all 239 matches at 18.50 ms p90 and had a 55 ms
Edge gap. Both runs belong in the record of the attempted sub-20 ms
qualification. [Git provenance and measurements](index.json)

## Reconstruct the FE35 sender source

The original build note records the full ELF SHA-256 for `neo35-quiet`,
`9bb06e41d92d9841a26e0f870a88e2cb7ca8237d761e858869d658a0e59ca772`.
The retained ELF matches the catalog and the build note. Its compiler
metadata reports GCC 16.2.1. The installed FE35 profile used report
`0x35`, 512-frame callbacks, a 400 µs send-phase margin and a 60 ms
startup quiet interval. The historical fake-writer fixture used 82 ms.

The source generator composes the upper-range compact report writer
with phase pacing and adjustable re-prime. The Python transforms,
fake-writer template and runner are byte-for-byte copies in their
original relative layout. The [FE30 C input](archive/senders/fe30-live.c)
matches the SHA-256 checked by the original transform. This command
supplies explicit checkout paths and generates the historical trial
variant into a fresh output file.

```sh
mkdir -p dist/fe35-source
python3 -I -B research/archive/analysis/linuxaudio-neo34-quiet/prepare.py \
  research/archive/senders/fe30-live.c dist/fe35-source/trial.c \
  --isolated-trial
```

The original runner compiles the trial variant in its pinned local
container image and removes the temporary build directory. The recipe
and retained ELF substantiate the source lineage. A reproducibility check
at the ELF level still requires rebuilding with that image and comparing
the resulting SHA-256 with the catalog. [Original build runner](archive/analysis/linuxaudio-neo34-quiet/run.sh) · [Git provenance](index.json)

## Use the catalog in the release

Open **Tuning → Historical profiles** to look up a preset. **Copy to
tuning draft** loads compatible knobs into the current editor. Review the
preview of the release mode, route and report before copying. The
headphone and speaker entries share one historical executable. Their
drafts start with optional features off, so the headphone draft uses
`0x34` and the speaker draft uses `0x36`. The archived manifest lists
`0x36` for both. Use **Apply changes** after comparing the draft with
the saved recipe. Historical measurements belong to their recorded runs.

## How the historical picker evolved

The first overlay made a gameplay profile a complete recipe. It pinned the
sender hash, HID report, FE, callback request, pacing and startup quiet
interval. It asked for one re-prime per new stream after fresh telemetry
confirmed the expected settings. The original FE34 bundle stayed in the
staging fixture after a longer hardware run flagged a cut. The later catalog
kept the installed FE38 fallback byte-identical while adding other choices.
Switching a profile restarted Edge audio and left the SteamOS default
output to the user.

The picker separated the saved selection, the sender's confirmed settings
and the actual SteamOS output. It also used a shared recorder lock so a
stale chart could never authorize an edit during a standalone capture.
The historical fake-service fixtures checked failed-start rollback,
restoration of saved tuning, and live FE changes during a local recording.
An isolated browser preview checked the desktop and phone layouts using
synthetic readings. A November 26 deployment receipt recorded that the
FE31 sender process, selection and SteamOS default survived the picker
update. That deployment check left tuning and capture idle.

The old installed-profile wrapper separately checked the active SteamOS
session, sender, default output and adapter at the start and end of a
generated paired-jack probe. It offered a 60-second screen and a
486-second run with 480 seconds scored. A completed probe established
the generated signal's latency in that session. The
[gameplay workflow](GAME-MEASUREMENT-CONTROLS.md) records the additional
observations needed during an actual game. [Original records and source pins](index.json)

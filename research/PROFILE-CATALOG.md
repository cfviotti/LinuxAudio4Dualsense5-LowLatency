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
| Original | `7deb9c25` preferred, `03ddcbaa` fallback | Editable legacy sender with a conditional same-sink re-prime executable. The exact source-to-binary pair remains open. The release compact lab provides current tuning. |
| FE38 gameplay | `e281a67d` | Historical phase-paced 0x36 sender. The phase/re-prime experiment identifies its generator family. The exact build has no release player mode. |
| FE35 low latency | `9bb06e41` | Historical 0x35 sender. The installed quiet interval is 60 ms. Some study arms used a different interval. The exact build has no release player mode. |
| LinuxAudio stock baseline (Edge) | `65660791` | Legacy picker adapter. The later source-documented [upstream control](ALTERNATE-PATHS.md#upstream-with-a-single-control-byte-change) was a separate binary. |
| FE33 compact | `45946318` | Historical upper-range 0x34 sender. The compact lab can draft the recorded FE and other compatible values. |
| FE31 and FE29 compact | `021d0f35` | Two recipes for the same historical 0x34 sender. Use the saved FE to distinguish them. |
| Experimental FE0 through FE28, plus FE26 opt-in hold | `0cf398ef` | Exact [common generated C](archive/senders/compact-fe0-28.c). The FE26 hold was a separate policy. A draft leaves radio controls to the current system. |
| FE24 label candidate | `e8787cf1` | Historical label-only change on the common experimental lineage. Its exact generated file remains open. |
| FE24 fixed 512 | `e9743e85` | Exact [earlier private-driver C](archive/senders/fe24-private-512.c). This predates byte-65 feedback. |
| FE24 feedback 512 | `7a2f3fa6` | Exact [qualified source](../lowlatency/sender/final_fe24.c). Select **Restore tested FE24** for the corresponding release recipe. |
| Final FE24 Lab | `0e91b066` | Exact [historical FE-adjustable C](archive/senders/fe24-adjustable.c). The current compact lab adds settings beyond the earlier FE control. |
| FE24 features jack and speaker | `ccc1ce30` | Exact [historical optional feature C](archive/senders/fe24-playback-features.c). Use the release's optional playback and mic lab to draft the route. |

The compact `FE23` and `FE25` menu entries share `0cf398ef`. The timed trial
used `489df4bd` and `0a4ac4c1` for those FE settings instead. Likewise,
the FE24 in that timed trial was the common experimental sender, before
the final `7a2f3fa6` feedback build. [Timing history](HISTORY.md#3-lower-delay-and-game-callback-isolation)

## Use the catalog in the release

Open **Tuning → Historical profiles** to look up a preset. **Copy to
tuning draft** loads compatible knobs into the current editor. Review the
visible mode and settings, then use **Apply changes** when ready. The
release sender, route and scan settings shown in the UI are the settings
that apply. Historical measures remain attached to the recorded runs.

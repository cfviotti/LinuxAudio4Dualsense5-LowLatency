# Why the fastest readings did not become defaults

The rig records the wired Deck jack and the Bluetooth Edge jack on one ADC.
A negative Edge-minus-Deck value means the Edge signal reached that ADC
first. Both signals took positive time to arrive. This mattered because
changes to the game, analog reference or recorder could move the difference
without changing Edge playback.

## FE21 could arrive earlier, with cuts

A November 27 comparison used a common release cue and compared FE21 with
FE22 at fixed graph settings. A follow-up aligned the same 17 markers in
both runs after the strict analysis failed at FE21 marker 13. All 17
retained markers had earlier Edge arrival under FE21 within the measured
bounds. Median release-to-ADC time was bounded at 28.15–31.14 ms on Edge
and 31.67–34.99 ms on the wired Deck for that FE21 arm. This gives evidence
that the Edge output itself moved earlier on those markers. The exclusion
and the scope of the measurement leave continuity unresolved.

Short physical screens found negative results at FE20 and FE21 with
ordinary and held Classic page scan. Some six-second runs were clear.
Other starts with the same settings had cuts or shifted into a higher-delay
state. After a good 200 µs send-margin short test, a longer bracket fixed
the sender, Edge, held page scan, low-delay Opus and observed 512-frame
callbacks. Each arm independently restarted the sender and scored about
31 seconds.

| Send margin | PCM ready to host write p90 | Edge minus Deck p90 | Detected Edge-only clusters | Unresolved windows |
|---:|---:|---:|---:|---:|
| 400 µs | 507 µs | 5.62 ms | 15 | 10 |
| 200 µs | 401 µs | 5.50 ms | 7 | 2 |
| 400 µs | 506 µs | −3.50 ms | 9 | 2 |

The faster margin advanced the host write by about 100 µs. The two
400 µs controls differed by 9.12 ms of analog p90 with almost identical
host timing. The trace ended at `hidraw`, so it could not distinguish
controller playback, radio changes or a difference in initial buffer state.

Silent warmup failed to stabilize the same low-delay mode. Reduced Opus
prediction also left scored events in a separate short bracket. With
Classic page scan held off, a test compared no observed BlueZ discovery
with deliberately initiated Classic inquiry and LE discovery. Both
discovery exposures had too little matched analog coverage to report p90.
All three passive controls had cuts. This comparison leaves the effect
of those discovery exposures unresolved.

### Seven fresh starts with repeated send-margin controls

A separate short sweep interleaved three other send margins with four
400 µs reference starts. All seven arms used the same instrumented
sender with FE21, compact byte 8 set to 28, Classic page scan held off,
512-frame callbacks, low-delay Opus and a 250 µs worker polling interval.
The host timing runs from PCM ready to the local write. The analog
timing compares the two jacks on the same ADC clock.

| Arm | Send margin | PCM ready to write p90 | Spacing clamps | Edge minus Deck p90 | Detected / unresolved | Startup audit |
|---:|---:|---:|---:|---:|---:|---|
| 1 | 400 µs | 497 µs | 0 | −0.12 ms | 0 / 0 | No confirmed gap |
| 2 | 200 µs | 411 µs | 6 | −3.88 ms | 0 / 0 | No confirmed gap |
| 3 | 400 µs | 509 µs | 2 | −3.50 ms | 0 / 0 | Unverified |
| 4 | 700 µs | 811 µs | 10 | −3.38 ms | 3 / 0 | Confirmed early gap |
| 5 | 400 µs | 511 µs | 2 | −3.62 ms | 2 / 1 | No confirmed gap |
| 6 | 1,200 µs | 1,307 µs | 0 | −2.88 ms | 3 / 0 | No confirmed gap |
| 7 | 400 µs | 506 µs | 0 | −3.62 ms | 4 / 0 | Confirmed early gap |

The 200 µs arm had no detected events in 6.5 scored seconds. But the
unchanged 400 µs arms spanned 3.50 ms in analog p90 despite similar host
timing, so the favorable short result cannot be attributed to the margin
alone. Startup is assessed separately from scored events. No confirmed
gap is not proof of uninterrupted startup, and an unverified startup
must stay unverified. The sweep does not measure Bluetooth airtime or
controller buffering and does not qualify an endurance setting.

The [historical aggregate JSON](examples/fe21-send-margin-sweep.json)
preserves the arm order and selected measurements. It is not an export
in the current sweep schema.

## A lower FE28 result failed to repeat

Changing a compact report byte next to FE produced one clean eight-minute
run at 10.38 ms p90 over the wired Deck jack. A fresh start measured
10.00 ms p90 over its partial recording and stopped after two detected
Edge mutes near 51 seconds. The measurements leave the cause open and
rule out a simple model where a fixed 10 ms output frame goes uncorrected
at the observed report rate. [Paired brackets and timing analysis](PREFIX-ASSAY.md)

## Silent pre-roll improved the opening waveform but added wait

An earlier FE29 test re-primed playback without reopening the Bluetooth
link. The change in paired delay was 3.76 ms lower than a matched no-op
at 2–8 seconds and 3.38 ms lower at 8–16 seconds. An Edge-only mute and
skip cluster followed about 32 seconds after the reset. The follow-up
asked whether the reset could finish before the Program signal began.

The startup comparison used a fresh sender for each arm, the Deck's
built-in Bluetooth adapter and ordinary Classic page scan. The warm-up
fed zeros to the normal startup path. It waited for a successful silent
report before the re-prime, another successful report after completion,
and verified probe links before releasing the original Program waveform.
The analyzer used the wired onset ramp to select the same probe repeat
on both jacks. The first matching 25 ms block is an offset within that
opening waveform, not a measurement of time from launch to audible sound.

| Profile | Startup | First matching block offset, Edge / Deck | Settled Edge minus Deck p90 | Continuity observation |
|---|---|---:|---:|---|
| Installed FE29 | Direct Program | 25 / 0 ms | 12.88 ms | No confirmed Edge-only cluster, one unresolved annotation |
| Installed FE29 | Silent pre-roll | 0 / 0 ms | 11.88 ms | No confirmed Edge-only cluster, one unresolved annotation |
| Temporary FE28 | Direct Program | 25 / 0 ms | 10.75 ms | None detected |
| Temporary FE28 | Silent pre-roll | 0 / 0 ms | 11.00 ms | One unresolved mute annotation |

Both FE29 arms had 58 seconds of contiguous waveform coverage. Each
warm-up queued 44,032 zero frames, about 917 ms at 48 kHz. The FE29
wired Program start also landed 921.875 ms later than in its direct
arm on the recorder timeline. That comparison includes harness timing
and does not predict how much wait a production implementation would
add. The pre-roll recovered the first analyzed block in both trials.
It did not improve FE28's settled p90 or meet its strict sub-11 ms
continuity gate. One fresh start per condition does not establish a
lasting latency change or justify enabling a silent pre-roll by default.
[Historical aggregates](examples/fe28-fe29-silent-startup.json)

## Startup drift can resemble a game-induced delay

The 512-frame private driver removed one source of stale samples when a
client asked for smaller blocks. A later candidate still showed small
post-exit shifts. In the same executable's no-client control, the three
corresponding checkpoints shifted by +0.49, +0.66 and +0.39 ms. The client
run shifted by +0.97, +1.27 and +1.07 ms at its exit checkpoints. Both
traces also showed an early dip in the paired delay. Those results made
start-to-start drift part of the diagnosis. The buffer size shown by
PipeWire alone could only verify the callback behavior.

The selected FE24 build kept the private driver, accounted for late wakes
and initialized the byte-65 feedback state on each new stream activation.
It also kept a tighter bound on the clock correction while the initial
trend settled. In the 224-second mixed-client run the sender observed
512-frame callbacks throughout, with zero carry events, write failures
or detected continuity events. Edge median changes on exit were +0.44,
+0.41 and +0.43 ms. Subsequent game measurements used the same probe for
each game's before, active and after phases. Those results and the
endurance result apply to the archived build and rig.

[Method and reference results](README.md) · [Run index](index.json)

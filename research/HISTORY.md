# How the low-latency profile was developed

The project began with a specific playback problem. Pair a DualSense Edge
over the Deck's built-in Bluetooth, plug a wired headset into the
controller, and use it for local or streamed games. The release traces
back to LinuxAudio4Dualsense5, and the investigation included other
senders and earlier configurations that did not meet the same bar.

## 1. Early listening trials

On November 8, 2026, physically connected Bluetooth Edge headphones
played audible audio in Neo, vDS and a local LinuxAudio build that
recognized the Edge's Bluetooth product ID. In the listening trials,
all three had some kind of audible interruption or crackling. Gains
varied, and these were qualitative tests. A direct probe of the Edge's
left and right channels verified audible stereo in the LinuxAudio and
Neo tests. Early audio routed to a live game also exposed a controller
disconnect and input loss. Those short comparisons left reliability and
latency open.

vDS used an emulated wired USB interface and required a temporary change
to Bluetooth input handling for that experiment. It reconnected and
recreated the audio sink in one trial. A separate vDS change in send
cadence did not produce a clear listening improvement. A microphone
mask experiment could change labelled input traffic, but the first
counter ignored a second microphone subtype. That made early claims
about no mic packets too broad. Host transmit timing and digitally
decoded packets also could not determine the sound emitted by the Edge.
The intermediate tapping trials helped guide later measurements.
[Listening and tapping](MEASUREMENT-HISTORY.md#listening-and-tapping)

## 2. Same-clock measurements and the FE control

By November 10, the test paired the Deck and Edge jacks on the same
Windows stereo input with each branch first verified separately. It
played a known nonperiodic waveform and matched both analog channels.
A host digital monitor confirmed the source reached each sender branch
during the run. The paired timing compares electrical output delay.
A host write returning successfully still says nothing about reception
or analog playback on its own.

An early LinuxAudio comparison used one executable and changed the
controller control byte from FE32 to FE24 and back. Each arm captured
about 12 seconds of active signal.

| Arm | Edge after Deck median | Edge/source correlation |
|---|---:|---:|
| FE32 before | 36.485 ms | 0.929 |
| FE24 | 23.537 ms | 0.476 |
| FE32 after | 35.896 ms | 0.931 |

The faster FE24 arm had substantially poorer correlation and many short
low-energy candidates, so this configuration did not qualify as the
player profile. The five-millisecond analysis slices overlap. A run with
542 flagged slices did not establish 542 independent audible cuts. An
extended waveform search recovered some signal at a different lag and
left most flagged slices unresolved. This investigation treated FE as an
empirically tuned byte. Its precise firmware semantics remain unknown.

On November 12, installed Neo was compared with upstream LinuxAudio
adapted only to recognize the Edge. Using the same known waveform and
rig, the Edge-after-Deck medians were 53.946 ms on Neo, 65.465 ms on
LinuxAudio and 51.882 ms on Neo after switching back. The comparison
used a different gain between sender configurations. It established an
observed difference between those setups over a short bracket. The
later November 29 upstream comparison used a different probe setup and
reports its own results.

## 3. Lower delay and game callback isolation

On November 26, changing the Deck from fast to standard Classic page
scan shifted the recurring host input gaps from 160 ms to 1,280 ms
apart. Under standard scan, FE35 finished two long runs at 18.38 and
18.50 ms p90 above wired. FE33 later finished two at 16.00 ms p90.
Both pairs had continuous verified audio with no detected Edge-only
or unresolved events. [Scan comparison and failed arms](SYSTEM-POLICY.md#earlier-fe35-and-fe33-trials)

The November 28 eight-minute comparison used three pinned sender builds
and held Bluetooth page scanning. FE23 had an interruption around
352 seconds. FE25 had no classified Edge-only events but added 6.12 ms
median and 7.38 ms p90. FE24 had no classified Edge-only events, one
unresolved opening window, and added 4.62 ms median and 6.75 ms p90.
Those results apply to those specific builds.

Bench tests then reproduced a game-use problem. A shared PipeWire
driver could switch the Edge from a 512-frame callback to 256 frames.
When the client exited, the sender could carry a stale half block
forward and recover inconsistently. One FE24 run went from 35.33 ms
Edge median to 40.43 ms, then stayed at 41.25 ms after returning to
512. The wired reference was 28.34 ms initially and 28.11 ms afterward.
An attempted FE25 idle re-prime failed to acknowledge recovery in one
of the brackets.

The eventual sender gives the Edge sink its own 512-frame timer driver
and verifies the actual callback size. Frame accounting, startup priming
and an empirical timing feedback signal from input byte 65 address
different stages of the pipeline. The feedback signal is useful as
observed. Its exact Sony-defined meaning remains open. The subsequent
qualification exercised 128-, 256- and 1024-frame synthetic clients,
local Sonic Mania, local Resident Evil 4, and a 960-frame Steam Remote
Play stream.
[Game transitions](MEASUREMENT-HISTORY.md#following-a-game-launch-and-exit) · [Frame recovery checks](FRAME-RECOVERY.md) · [Controller feedback and controls](FEEDBACK.md)

## 4. Qualification and its limits

The final qualification used the fixed Program waveform at -30 dBFS,
two physical jacks on one ADC, and a qualified FE24 build. It retained
1,919 overlapping timed windows across 480 scored seconds. With Classic
page scanning held off it measured 5.50 ms added median and 5.88 ms
added p90, with zero detected cuts. Jack unplug and replug returned
the expected route and scan policy on that Deck. A separate comparison
with ordinary Classic page scanning measured 6.25 ms added median and
one detected interruption in a short FE24 run. The corresponding
upstream-with-Edge-ID arm measured 47.62 ms with zero detected cuts.

The endurance recorder used WASAPI exclusive at 48 kHz, with 1,440-frame
packets (30 ms). All three delay rows summarize the same 1,919 pairs.

| Quantity | Median | p90 |
|---|---:|---:|
| Probe release to Deck jack in the capture | 72.76 ms | 73.00 ms |
| Probe release to Edge jack in the capture | 78.32 ms | 78.65 ms |
| Edge minus Deck | 5.50 ms | 5.88 ms |
| Reported timing uncertainty | 1.64 ms | 1.82 ms |

The uncertainty row describes the timing calculation. It leaves the
common offset from the recorder uncalibrated. All 480 scored seconds
had matched and timed coverage on one ADC timeline. Audio before the
first anchor remains unverified. [Endurance result](examples/fe24-endurance-result.json)

### Ordinary scanning on a packaged FE24 candidate

On December 12, 2026, package revision `2cf66a1` completed 480
scored seconds with the optional scan hold off, normal page scanning on
and the sender at 512 frames. The recorder used WASAPI shared at 44.1 kHz.
The Edge measured 5.00 ms median and 6.38 ms p90 behind the wired jack.
The verifier accepted the latency, coverage and build checks. It failed
continuity because it found seven suspected Edge-only interruption
clusters and eight windows with unresolved event annotations.

All seven clusters included attenuation that the energy detector flagged
while the wired branch stayed matched. Three also had waveform shifts
that could indicate a replay or skip. The waveform evidence does not
establish either mechanism. The raw PCM was not saved, so the detector
flags do not independently establish what a listener heard. This run
used a different build and recorder mode from the historical held-scan
run. It cannot isolate the effect of page scanning. [Ordinary-scan verifier summary](examples/fe24-ordinary-scan-package-result.json)

### Normal scan and the optional hold on the same package

The December 12 package `814c4cb` ran two separate 488-second
Program captures on the prepared Deck. Both used the built-in
Bluetooth adapter, sealed FE24, a 512-frame sender and the same
stereo WASAPI shared input at 44.1 kHz. The program was set to
−30 dBFS and the detector used 500 ms windows. Both results cover
480 scored seconds of matched waveform, beginning 0.25 seconds
into the recording.

| Classic page scan | Edge minus Deck median / p90 | Edge-only candidate clusters | Unresolved windows |
|---|---:|---:|---:|
| Ordinary | 4.62 / 5.62 ms | 4 | 4 |
| Held off with the optional helper | 4.50 / 4.88 ms | 0 | 0 |

The held run finished within one lease and the operator verified
restoration of the original adapter settings. The ordinary-scan
verifier still reports a continuity failure for the ordinary run.
The two runs used identical package binaries and were started
separately, so they leave start-to-start variability and behavior
through lease renewal open. The count describes a waveform screen.
The measurements cannot identify the cause of a cut or show that
the audio was audible to a particular listener.

On this same archive, Sonic Mania ran at 256 frames while the
Edge sender stayed at 512. The timed recovery probe returned to
a 5.25 ms paired median in fixed intervals before launch and
after exit. The two-version installer test verified install,
update, rollback and uninstall with an existing Bluetooth pairing.
First-time setup and pairing, physical game input and Remote Play
were outside these checks. [Exact package evidence](examples/fe24-package-scan-and-game-result.json)

### Release candidate under the hold

The exact `5b521d7` archive passed the held-scan qualifier at
**4.50 ms median and 4.75 ms p90** over the Deck jack.
All 1,919 windows in the 480-second interval matched, with zero
detected cuts or unresolved windows. The live sender and probe
matched that archive's verifier receipt.

A separate 60-second probe captured one hold renewal on the same
sender stream. The scan readback showed ordinary scanning restored
and then a new confirmed hold. It found zero detected cuts in the
57-second scored span. One unresolved startup window was outside
that span. Selecting the Deck output released the second hold.
The adapter settings, prior output, and user services were restored.
[Qualification and renewal receipt](examples/fe24-held-release-result.json)

### Local Sonic Mania with the scan hold

On the same `5b521d7` archive, one continuous Program probe covered local
Sonic Mania launch and exit under a single scan hold. Sonic's normal
audio reached the Edge sink. The test then muted only Sonic's stream
while recording the same probe at both headphone jacks.

| 12-second phase | Edge over wired median / p90 | Matched windows | Detected Edge-only cuts |
|---|---:|---:|---:|
| Before Sonic | 5.50 / 6.00 ms | 47 | 0 |
| Sonic running | 3.00 / 3.62 ms | 47 | 0 |
| After Sonic | 4.88 / 4.88 ms | 47 | 0 |

All scored windows matched and none registered an unresolved event.
The timing result describes the probe while the game was open.
Normal game audio at the physical jack and controller input require
separate checks. The test restored game mute and gain before exit and
verified the previous system output, service settings and scan policy.
[Scored example](examples/fe24-held-sonic-result.json)

### What the normal-scan cuts looked like

Separate diagnostics kept the original 44.1 kHz stereo samples and
also observed when controller input arrived at the host. Both runs
confirmed an interruption in the Edge branch. In the first, Edge
level fell about 34 dB while the wired signal stayed within 2 dB
of its baseline. The recorder reported no timing interruption
around the dip. Both dips began within 11 ms of the end of a
host input gap longer than 21 ms. Short gaps at the same phase
also occurred during clear audio.

A trace-only sender joined 16,848 of 16,850 probe callbacks to
the host writer. Most reports had less than half a millisecond
of room to move earlier with their neighbors fixed. In an offline
replay of one suspected timing interval, a 2–3 ms allowance and
a causal predictor left the counts near long gaps unchanged.
Even a schedule using exact future gap times needed a budget
of 5.83 ms to clear every hypothetical interval with a 1 ms
guard. This is a host scheduling result. The receiver's cause
and the effect of new pacing on audible cuts remain open.
[Scalar diagnostic example](examples/fe24-normal-scan-cut-timing.json)

### Comparing the recorder modes

The two-source timing fixtures and the continuous Program used different
start definitions. Windows shared and exclusive recorder modes also
shifted the absolute readings for both jacks. Differences within the
same capture are the clearest comparison. Independent medians or
percentiles from the two jacks cannot be subtracted to derive a paired
median or p90. In the 30-second shared-polling cross-check, the Edge
median was 33.45 ms and the paired median was 4.12 ms. Those readings use
the earlier recorder reference. [Shared and exclusive recorder comparisons](MEASUREMENT-HISTORY.md#why-the-individual-jack-numbers-moved)

In later short tests, both the earlier FE24 build and the optional
playback build had brief dips. The Edge often took several additional
milliseconds to resume. The ordinary output path with every optional
feature off had a similar delay to the earlier build, within the
variation observed in those short runs. Live spectrum and LEDs were
seen. The bass sender reported outgoing vibration during right-channel
pulses, which left physical motor response in that run unconfirmed.
A mic-on attempt decoded 34 mic frames before Steam requested
disconnect. A valid mic-on headphone latency measurement remains open.
[Optional audio experiments](OPTIONAL-AUDIO.md)

## 5. Remaining comparisons

Some lower FE combinations briefly preceded the wired jack. The matched
controls, longer tests and startup diagnostics explain why those readings
did not become release profiles. [Failed candidates](FAILED-CANDIDATES.md)

These measurements do not resolve performance on standard DualSense,
native PS5 headset behavior, or direct comparisons with aptX. Projects
like Neo, PadForge, vDS, Decky DualSense Wired and DS5Dongle helped
clarify packet layout, timing, haptics and how to test the physical
output. Their measurements use different signal paths and conditions.
[Prior art](PRIOR-ART.md) · [Run index](index.json)

### Windows Remote Play in Gaming Mode

On December 13, 2026 UTC, the exact `9aed5ac` draft archive ran
Resident Evil 4 over Steam Remote Play on the prepared Deck. The Edge
used the Deck's built-in Bluetooth, its existing pairing and the
optional Classic Bluetooth page-scan hold.

The active stream delivered game audio to the Edge sink. The test
then muted only that input while the same continuous Program probe
played through both jacks. Windows Line In captured both channels.
The probe level was −30 dBFS, with 500 ms analysis windows. Each
12-second scoring span began three seconds into its marked phase.

| Phase | Deck jack median / p90 | Edge jack median / p90 | Edge minus Deck median / p90 |
|---|---:|---:|---:|
| Before streaming | 29.80 / 29.90 ms | 34.50 / 34.62 ms | 4.62 / 5.25 ms |
| Stream active | 29.38 / 29.54 ms | 34.73 / 34.94 ms | 5.25 / 5.50 ms |
| After disconnect | 29.20 / 29.62 ms | 35.08 / 35.45 ms | 5.88 / 6.00 ms |

All 47 windows matched in each span. The detector found zero Edge-only
cuts and zero unresolved windows. An offline replay using the full
marked phases found a +0.56 ms change in paired median from before
launch to after exit and 512-frame Edge callbacks throughout. The
streaming client's own callback request was unverified. The original
game mute and gain, Steam launch choice and Deck audio route were
restored after the test.

The individual jack estimates include an uncalibrated common recorder
offset. The paired result measures the Edge's added playback delay on
the Deck. The stream's network delay, game-input response and clean
first-time pairing were outside the test. You can reproduce the
comparison with the same probe and recorder settings, one continuous
capture, and the gameplay markers.
[Gameplay qualification method](../docs/RELEASE-CHECKLIST.md#qualify-the-fe24-headphone-profile)

### Reconnecting the existing Bluetooth bond

On the exact `9aed5ac` draft, a BlueZ disconnect removed the Edge
output and restored ordinary scanning. The controller remained
paired. The host's reconnect request alone did not restore the link.
Pressing PS brought back the same bond, a new Edge sink and its
previous gain and mute state. The probe then ran with the scan hold
active again.

| 12-second scored span | Edge over wired median / p90 | Matched windows | Detected Edge-only cuts |
|---|---:|---:|---:|
| Before disconnect | 5.12 / 5.75 ms | 47/47 | 0 |
| After reconnect | 5.00 / 6.38 ms | 47/47 | 0 |

Both spans used the same Windows recorder and Program probe. There
were zero unresolved windows. This was a disconnect and recovery
check with an existing bond. The test left sleep, suspend, physical
headphone jack changes and first pairing open.

### Gaming Mode volume on the wired jack

On December 13, 2026 UTC, changing Gaming Mode's **Audio → Output**
slider from 75.0% to 39.3% lowered the 700 Hz reference signal at the
Deck's physical headphone jack. The change was 14.61 dB before
installation, 14.37 dB with draft `9aed5ac` installed and 14.45 dB
after removal. The same Windows Line In captured the wired branch in
all three conditions. Each trial restored the original route and
volume. This verifies the software slider and the wired signal level.
The hardware volume buttons, speakers and live Steam menu sounds
remain separate checks.

### Installation with a disconnected Edge

On December 13, 2026 UTC, draft `9aed5ac` was installed as a regular
user on the prepared SteamOS Deck while its already-paired Edge was
disconnected. The service entered its waiting state with no sender
process or Edge output. The ordinary Deck output stayed selected.
After a PS press, the same service detected the Edge headphone jack
and exposed its output with normal scanning on. The trial preserved
the existing Bluetooth pairing and restored the previous audio
configuration after uninstall. First pairing on a clean SteamOS
installation and audio after that first pairing remain unverified.

### Physical PS input during FE24 playback

On December 13, 2026 UTC, a physical PS press on the Bluetooth Edge
opened Steam's side menu in Gaming Mode while draft `9aed5ac`
was sending the Program probe with FE24 and the optional scan hold.
A non-grabbing Linux input observer recorded one hardware press and
release. The paired analog intervals before and after the input
window measured 5.38/6.00 and 4.25/4.38 ms median/p90 over wired.
All 31 windows per interval matched, with zero detected cuts or
unresolved windows in those intervals.

The test verified the PS button reaching Steam during the running
probe. Face buttons, sticks, input latency, Steam menu audio and
the waveform at the instant of the press were outside its scope.

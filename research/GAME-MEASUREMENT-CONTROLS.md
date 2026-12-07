# How a single game launch could support both measurements

The historical FE24 workflow used the Program probe for latency before,
during and after a game. It made a separate launch to screen unmuted game
sound for interruptions. The later Stage 3 prototype tried to design a
single-launch workflow without letting the two signals interfere.
[Historical gameplay results](MEASUREMENT-HISTORY.md#following-a-game-launch-and-exit)

The design keeps one Program feeder, one stereo ADC timeline, the same
sender stream and the same game process. It leaves the Program linked while
temporarily muting it for the unmuted game interval. After that check it
restores the Program before closing the game, so the exit still has a
paired timing reference. The proposed goals were three 30-second Program
phases and 20 contiguous seconds of assessable unmuted game audio. Game
audio uses a separate continuity screen.

## Controls before using a live game

| Control | Historical observation | What it establishes |
|---|---|---|
| Private mute and unmute | Virtual output peaks changed from 4396/4030 PCM16 counts to 0/0 and back. The feeder recorded 452 contiguous 512-frame callbacks overall. | The owned source could stay linked and running while muted in that private graph. |
| Replay across deliberate silence | Both channels in a saved physical recording were set to zero in memory between ADC seconds 42 and 67. None of the 85 interior windows matched. The previous phase and the settled recovery each retained 119 timed pairs. | The same matcher reacquired the probe after the constructed gap. Scoring resumed after a six-second settling allowance. An immediate post-exit comparison still needs its own evidence. |
| Cut a segment from the same ADC | A sealed replay selected 26.97 seconds of channel-zero audio and rejected missing packet metadata, a timestamp flag and an unflagged 3 ms jump. | The code could select a clock-bounded interval without restarting the recorder. The marker times were applied to a Program recording. |
| Preserve the game and Program owners | Mocked lifecycle checks covered owner replacement, monitor failure, a state change during the control call and cleanup. | Exact identities and control order can be checked in software. The injected observers carried no live game or PipeWire evidence. |

## Check ownership through a bound graph connection

Early controls addressed a node by its numeric ID after a graph snapshot.
An ID can be reused if a node disappears. A private prototype bound an owned
Program node by its ID and serial and verified the Properties response on
that bound object. Its same-connection synchronization fence and matching
response sequence let it test mute and unmute while the node and the two
links remained present. That controlled run saw 219 Program callbacks.

The follow-up also checked the exact link serials and advertised port
identities. It rejected a wrong node, port or link serial, an additional
visible link, and removal of an expected link. It saw 223 callbacks with
the unchanged node and two links. Both virtual outputs reached zero while
muted and recovered their earlier peaks afterward. A fence orders the
observations on that connection. Other clients and the game process still
need their own ownership and lifecycle evidence. The follow-up never
controlled a live game.
[Private route watcher source](archive/analysis/fe24-stage3-one-launch/node_route_probe.c)

## Reproduce the timeline checks

The [pure chronology checker](archive/analysis/fe24-stage3-one-launch/timeline.py)
and its [generated fixtures](archive/analysis/fe24-stage3-one-launch/test_timeline.py)
are exact copies. They use Python's standard library and fabricated scalar
records. The checker verifies one capture, game owner, sender stream,
launch and exit, and ordered intervals with sufficient reported coverage.
Independent analog evidence is needed to substantiate those inputs.

```sh
python3 -I -B research/archive/analysis/fe24-stage3-one-launch/test_timeline.py
```

The index pins the clock slice, mute-gap replay, prototypes and their
original evidence. The full signal replays depend on sealed private ADC
files and the corresponding original sampler and matcher. In this release,
Harness labels manually observed phases inside a continuous capture.
It leaves game volume and mute controls in SteamOS.
[Capture format](CAPTURE-FORMAT.md) · [Run index](index.json)

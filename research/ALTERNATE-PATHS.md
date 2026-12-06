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

## The first integrated Neo service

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

## Upstream with a single control-byte change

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

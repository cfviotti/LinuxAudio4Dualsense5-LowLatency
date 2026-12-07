# Full vDS lifecycle experiments

The [vDS audio component](ALTERNATE-PATHS.md#vds-audio-component) measured
the controller jack while leaving the ordinary Deck input path in place.
The full vDS candidate also presented a virtual USB controller. That
introduced a kernel module, virtual-port ownership, audio device discovery
and a Bluetooth service handoff. The following experiments tested some
of those boundaries independently. The release player uses the
LinuxAudio-derived sender on the ordinary SteamOS Bluetooth path.

## Virtual port close and reopen

On November 9, a networkless Deck-kernel guest forced an old port close
to overlap a new open. In the original ordering, the old close could
disconnect the newly connected virtual controller. The candidate kept the
port reserved until its disconnect call returned. During the same forced
overlap, an independent open remained busy. A clean build of the candidate
also passed the serial open, duplicate, close and reconnect checks.

The 600 ms pause was inserted by the fixture to expose the ordering. It
gives no estimate of the original race window. A later open-file device
unbind experiment stopped after its closed-file control. The archived
result leaves unbind with an open file and complete shutdown unverified.

## Combined guest lifecycle

On November 10, the combined candidate used the reordered close and a
guard that rejected the exercised USB audio input setting before mutating
state. The guest ran two serial cycles of connect, generated stereo audio,
fabricated input, disconnect and module removal. Its fake transport observed
380 and 381 audio reports respectively, with 180 fabricated input writes
and zero application drops in each final cycle. An earlier pass counted
two and one end-of-stream drops. Both final cycles confirmed the module
and virtual port were absent after cleanup.

The guest ran selected real daemon handlers with generated inputs. It
did not run the complete daemon service loop or use physical Bluetooth.
The two serial cycles do not cover the forced close overlap in the combined
build, real controller input, stereo at the jack, microphone routing or
gameplay. The exact kernel, module and source hashes are preserved in the
original run notes pinned by the [index](index.json).

## Cleanup and the Bluetooth handoff

| Experiment | Result | Limit |
|---|---|---|
| Generated host inventory and rollback | Rehearsed partial acquisition, foreign takeover and repeated cleanup. The model preserves a later manual sink selection. | All resources were simulated. The model never started a service or opened a device. |
| Disposable guest guardian | After the synthetic owner received `SIGKILL`, its guardian closed the owned guest port, unloaded the module and exited with confirmed cleanup. | One guest test. It did not exercise a host service handoff, guardian death or an uninterruptible operation. |
| Existing BlueZ guests and builder | The November 11 inventory found no systemd system manager or Bluetooth daemon in 31 retained initramfs archives. The later builder did not produce a booted real-manager guest. | One extraction failed with an ownership error. A later failure's tar stderr was incomplete, so its cause remained open. |
| Shared writer lease | Five generated controls checked exclusive cooperative ownership, replaced locks, recovery latches and runtime-directory permissions. | Only cooperating writers observe the lease. It does not restore Bluetooth or prove another process has no write path. |

The full-daemon design under study used direct Bluetooth HID listeners.
Its documented handoff removed BlueZ's input plugin for the entire daemon,
which could affect other controllers and peripherals. A per-device handoff
was not established. The historical physical plan also recorded two
unavailable noninteractive privilege paths and no complete host owner
that could restore the service after a failure. A positive guest result
therefore did not qualify a full-daemon physical run.

The [portable fixture source](archive/README.md#vds-ownership-rehearsal)
preserves the simulated rollback and cooperative lease controls. The
original VM images, build cache and logs remain in the private inventory.

## Full-daemon queue timing

The November 11 instrumentation attached a monotonic enqueue time to each
pending encoded item. It reported mean and maximum age when the local
socket accepted the item, and the maximum gap between successful accepts.
Fake-socket checks preserved accepted report bytes for the chosen sequence
with instrumentation both on and off. A full executable was built from the
timed source. The guest rechecked two handler lifecycles with instrumentation
off, so the full executable's live service and diagnostic overhead were
still untested.

The measurement starts after PCM extraction and Opus encoding and ends at
local acceptance. It excludes the radio, Edge playback and ADC. It is a
tool for locating a sender backlog during a simultaneous recording.
The archive pairs the original generator with the exact combined vDS
source and both fake-socket fixtures. The replay rebuilds the fixture
from these inputs. The original guest evidence still belongs to its
pinned kernel and module.
[Inputs and expected output hash](archive/README.md#vds-combined-queue-timing) · [Fake-socket replay](archive/analysis/vds-combined-queue-age/README.md)

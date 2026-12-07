# Neo's supervised startup and controller ownership

On November 10, 2026, the integrated Neo prototype tried to supervise one
Bluetooth HID writer from a Steam Deck user service. The supervisor opened
the selected Edge, passed that descriptor to the child and checked process
ownership separately from PipeWire output readiness. The later V0 playback
and reconnect measurements cover a different set of checks. [Earlier sender paths](ALTERNATE-PATHS.md#the-first-integrated-neo-service)

## Delegated startup before the first write

An intermediary inherited the already-open HID descriptor, a cooperative
writer lease, a Unix datagram control socket and a separate pipe. It waited
for a one-byte grant before executing the sender. Closing the grant pipe
before release left the sender unexecuted. The supervisor required the
blocked process to be the sole member of a dedicated child cgroup. It
checked the selected connection generation and the exact child's process,
descriptor and lease observations twice before releasing the gate. The
checks were sampled, and the advisory lease covered cooperating writers.
Matching descriptor metadata could miss a child that reopened the same
node.
[Archived exec barrier](archive/product/deck_edge_service/prewrite_gate_child.py)

The first transient `Delegate=yes` user-service probe on the Deck moved a
blocked child into a dedicated subgroup, verified that the subgroup was
populated, and released the child to run `sleep`. The probe observed an
empty subgroup after stopping the child. Two subsequent transient-service
runs exercised the launch barrier with a pipe in place of hidraw and a
harmless Python target. In both runs, the target's marker appeared only
after placement and grant, all three inherited descriptors were present,
the subgroup emptied after stop, and the lease could be acquired again.
The historical clean-source replay recorded 130 offline checks. This
evidence establishes the Deck's user-service delegation and the tested
ordering with generated children. [Archived delegation probe](archive/product/deck_edge_service/probe_user_service_cgroup.py) · [Run provenance](index.json)

## Why the global event check stopped Neo

Three later transient-service runs exercised the real Bluetooth Edge with
no audio stimulus. The speaker remained the default, and subsequent checks
still listed the Edge as connected.

| Startup run | Time and watchdog checks | Monitor report | Cleanup in the run receipt |
|---|---:|---|---|
| Third | 13.199 s, 42 checks | `kernel_event_not_yet_observed` | Unconfirmed |
| Fourth | 33.217 s, 109 checks | `kernel_event_origin_or_payload_uncertain` | Confirmed |
| Fifth | 10.583 s, 33 checks | `kernel_event_not_yet_observed` | Confirmed |

In the third run the receipt recorded a STOP acknowledgment and the
absence of the bound graph objects. It could not confirm process or cgroup
retirement during teardown. Later checks found neither the Neo process nor
its output. The monitor reports identify observations that triggered a
stop. The receipt did not retain the event responsible for the sequence gap,
so the device involved and the cause of that gap remain unknown. These
startups produced no audio or latency measurement. [Run provenance](index.json)

The monitor compared `/sys/kernel/uevent_seqnum` with the newest event its
listener had accepted. Linux allocates a global sequence number before
multicast. Event delivery can lag or have a narrower audience. Waiting for
the numbers to agree could stop an apparently connected session, and an
unexplained gap could still conceal a real selected-device event. The
source audit led to a narrower proposed check for the lifetime of the
already-open HID object. [Linux v7.2.7 event generation](https://github.com/gregkh/linux/blob/v7.2.7/lib/kobject_uevent.c#L605) · [Run provenance](index.json)

## Retaining the opened descriptor

The proposed check retained a duplicate of the verified open file
description through teardown. Poll errors or a different file description
were terminal even if the same pathname or inode appeared again. The
offline model required a live supervisor permit before each write. Its
generated cases include a write that remains possible
after the last healthy sample and before the monitor observes a fault.
The model passed nine historical checks with invented observations. It
does not open a device or measure a kernel, radio or shutdown deadline.
[Offline model](archive/analysis/neo-fd-anchor-lab/guard_model.py) · [Generated checks](archive/analysis/neo-fd-anchor-lab/test_guard_model.py)

From the source checkout or extracted release, the model and its checks
use Python's standard library.

```sh
python3 -I -B -m unittest discover -s research/archive/analysis/neo-fd-anchor-lab -p 'test_*.py'
```

A separate FD-only runner later exercised the prewrite and permit exchange
between Python and a Rust test process with fake identity and cgroup proof.
Its physical executable approval remained unset at that revision. Real
HID handoff, disconnect handling, gameplay input and jack audio remained
outside that evidence. [Run provenance](index.json)

# Replay the host Bluetooth timing checks

The Windows stereo recorder measures when audio reaches the two jacks on
one ADC clock. The Deck's HCI monitor observes traffic between the host
and its Bluetooth adapter. The replay compares bounded sender write times
with gaps in the host monitor to see whether a large host transmit gap
could coincide with an affected marker. Radio delivery and jack playback
remain outside the HCI monitor's view.

## Two hardware observations

On November 27, 2026, a 20-second FE28 capture returned 879 outgoing ACL
records and 879 completion events. There were no reported monitor drops,
but timestamps moved backward in arrival order 15 times, so the marker
join returned `unknown`. All 18 independent analog markers passed. The
aggregate host counts stand on their own. HCI completion events return
adapter buffer credits and cannot time the delivery of a specific report.

On November 28, three 20-second monitor bursts covered the high, low and
rising portions of a slow FE24 delay swing in one paired Program probe
recording. Each row uses 71 paired analysis windows across an 18-second
interior interval. The historical reducer aligned the bursts using Deck
and Windows clock echoes.

| Interval | Edge minus Deck median / p90 | Outgoing ACL records | Completed-packet count | Observed TX gaps over 15 ms |
|---|---:|---:|---:|---:|
| Early | 6.12 / 7.25 ms | 1,875 | 1,875 | 0 |
| Middle | 2.75 / 3.12 ms | 1,875 | 1,874 | 0 |
| Late | 6.50 / 7.00 ms | 1,875 | 1,875 | 0 |

The analog delay swung while the host monitor reported no transmit gap
over 15 ms. No Edge-only cuts were detected in these three intervals.
The data leave smaller host jitter, observation loss, radio behavior and
receiver buffering open. The single outgoing handle was anonymous, so the
comparison cannot identify the Edge from the HCI records alone. The FE24
table comes from a separate burst-level comparison, and the standalone
marker replay below does not regenerate it.
[Transport context](TRANSPORT-DIAGNOSTICS.md) · [Run provenance](index.json)

## Replay on synthetic input

These archived tools use Python's standard library and can be run from
the release source tree. The fixtures manufacture their input locally.
They need no adapter, sudo, recorder, or live sender. The historical
privileged capture helper and its installation policy are outside this
archive.

```sh
python3 -I -B research/archive/analysis/hci-ephemeral-lab/test_scrub_stream.py
python3 -I -B research/archive/analysis/absolute_branch_timing/test_align_hci_metadata.py
```

The [stream reducer](archive/analysis/hci-ephemeral-lab/scrub_stream.py)
reads BlueZ monitor btsnoop records from standard input. It discards
payload bytes and emits aggregate counts, timestamp bounds, and up to 64
gaps longer than 15 ms for a single observed outgoing handle. The fixture
covers synthetic payload suppression, adapter selection, malformed
framing, multiple handles, reported drops and timestamp reordering. The
reducer flags reordering even though it sorts transmit timestamps to
calculate gaps. The join uses that flag to withhold a timing claim.

The [marker join](archive/analysis/absolute_branch_timing/align_hci_metadata.py)
consumes the bounded observer JSON, with its wrapper's three Deck clock
samples, and JSONL sender write brackets. The reducer's direct stdout
does not contain the clock samples. The join requires the observer's
actual record span, a sampled clock-offset envelope no wider than 1 ms,
and exactly one unidentified outgoing handle. A covered marker can
report retained gaps possibly within 25 ms on either side of its write
bracket. Gap retention and monitor completeness both limit a zero count.
The tests demonstrate covered, boundary-ambiguous and outside markers,
plus rejection of missing or unstable clock samples, reported drops,
multiple handles and reversed timestamps. The clock samples bracket
launch and stop, and cannot detect every clock step in between.

The archived fixtures use invented timestamps and packet data. The
original recordings, host capture streams and sender receipts are not
needed for these controls and remain private.

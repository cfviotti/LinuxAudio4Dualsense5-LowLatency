# Isolating the Edge clock with a bounded audio queue

Changing the clock of a shared audio graph can move both the Edge and the
wired reference. The November 28 experiments separated those clocks by
putting a bounded FIFO on the Edge branch. The Deck jack still followed the
Program source. A playback node driven by the Edge clock read complete
512-frame stereo blocks from the FIFO. One Windows stereo ADC recorded
both jacks. The FIFO was a diagnostic and added delay to the Edge branch.
[Shared-clock comparison](CLOCK-AND-SCREENING.md)

## Check block preservation in a private graph

The bridge started only after the fixture was armed. It could hold eight
512-frame blocks and initially waited for four. Once started, an underflow
or overflow stopped the experiment. Internal ordinals checked FIFO order.
Independent Program labels checked the connection between the original audio
and the fake HID reports. A complete CRC said little about that audio content
on its own.

- A completed private fixed-rate sample played 150 blocks over 1.590
  seconds. Capture-callback entry to playback-callback entry ranged from
  38.03 to 38.72 ms. The fixture ended by design before a full-duration
  run. Its graph snapshots verified separate driver IDs at sample times.
- A controlled playback callback stall of 10.744 ms reproduced one unknown
  Program label in a successful synthetic treatment. The successful sham
  had no unknown interior label. Both had earlier startup failures.
  That distinguishes a valid fake packet from a verified Program block.
  The unknown label gives no evidence of the block's actual contents or
  a physical cut.
- The private run that moved a fake observer's energy reduction from Python
  to C accepted 9,944 ordered Program blocks across six rate arms. Its wired
  rate spanned 5.566 ppm and Edge rates were within 10 ppm of their targets.
  Prior intermittent exits remained unexplained.

## Physical comparison with the wired clock held steady

Two hardware attempts stopped before recording useful audio. The second
captured a termination on the arm signal. The corrected host-only lab
bridge blocked its control signals before PipeWire threads started and
then handled them in its event loop. Each completed row below is a separate
100-second score with all 399 timed pairs and zero detected cuts or
unresolved events. The first attempt at the one-block reversal had two
recorder timestamp outliers and only 397 absolute timing pairs despite
399 waveform matches. That attempt is excluded from the rate comparison.

| Lab FIFO and Edge cadence | Deck median / p90 | Edge median / p90 | Edge minus Deck median / p90 | Median FIFO capture-to-copy age |
|---|---:|---:|---:|---:|
| Four-block prefill, 0/−160 ppm reversal | 72.34 / 72.70 ms | 118.24 / 123.23 ms | 46.12 / 50.75 ms | 42.50 ms |
| Four-block prefill, fixed rate | 72.04 / 72.29 ms | 115.63 / 116.44 ms | 43.62 / 44.38 ms | 37.21 ms |
| One-block prefill, fixed rate | 72.19 / 72.31 ms | 80.51 / 82.02 ms | 8.38 / 9.88 ms | 2.65 ms |
| One-block prefill, 0/−160 ppm reversal retry | 72.52 / 72.72 ms | 81.67 / 86.40 ms | 9.12 / 14.00 ms | 5.76 ms |

The individual jack values include the recorder timing reference. During
the four-block reversal the wired rate spanned 2.14 ppm. During the
one-block retry it spanned 2.211 ppm. The Edge reached its target rates.
The queue age still moved. Subtracting measured source-to-encoder age from
the reversal-minus-control contrast gave a descriptive paired response of
**+0.229 ms/s** for four blocks and **+0.173 ms/s** for one block, each
expressed per +160 ppm rate change. These residuals describe the measured
data under the age model. The two arms had separate starts, and adjacent
pivots share history. They do not identify a controller buffer or provide
a feedback signal for the product.

In the fixed one-block recording the Edge medians across three consecutive
30-second idle windows were 80.68, 78.67, and 81.82 ms. The wired medians
remained within 0.05 ms. The measured source-to-ready age fell from 2.80
to 2.27 ms between the last two windows while the Edge median rose by
3.15 ms. Those broad age intervals do not assign arrival times to individual
reports. A separate held-out test using byte 65 reduced some mean absolute
errors but still missed the 1 ms criterion on both diagnostic holdouts.
Each holdout excluded a native ADC timestamp outlier from its absolute
timing rows. [Method and source pins](index.json)

## Reproduce the queue controls

The archive includes the exact FIFO header, private bridge and original
generated tests. The tests below use in-memory blocks. They check queue
order, the prefill rule and latched faults, without opening PipeWire.
The two-thread test waits for queue availability and checks memory
publication and data order. Real-time scheduling was outside this test.

```sh
src=research/archive/analysis/fe24-fifo-clock-bridge
cc -std=c11 -O2 -Wall -Wextra "$src/test_fifo.c" -o fifo-check
cc -std=c11 -O2 -Wall -Wextra -pthread "$src/test_concurrent.c" -o fifo-concurrent-check
./fifo-check
timeout 30s ./fifo-concurrent-check
```

The original graph fixtures and physical replay use additional pinned
generators, private compiler images, sender binaries and raw recordings.
The index lists those committed sources and evidence receipts. The archive
preserves the queue control and measured summaries. The private recordings
and binaries remain with the original research.

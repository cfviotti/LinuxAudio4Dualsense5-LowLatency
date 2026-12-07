# Reproduce the historical vDS queue fixture

This Linux replay generates the exact timed candidate source and
exercises the same fake-socket queue and byte-parity checks as the
November 11, 2026 investigation. It uses generated PCM and Unix socket
pairs. Both fixtures rename the real daemon entry point and supply their
own. They require no controller, microphone, kernel module, Bluetooth
daemon, audio server or privileged commands.

Use Bash, Python 3, CMake, GCC with C++20, a linker supporting
`--wrap=send`, and development headers for Linux, libopus and BlueZ.
Provide a disk-backed cache directory with `XDG_CACHE_HOME` if the
normal user cache is memory-backed. The command builds serially into a
private temporary directory under the cache and removes it on exit.

```sh
bash research/archive/analysis/vds-combined-queue-age/replay.sh
```

The launcher verifies the archived sources before generating the candidate
and checking its SHA-256. It changes only the old `/work` log paths in
temporary copies of the fixtures. The queue fixture checks trimming,
successful sends, rejected sends, reset and both enqueue paths. The
wire fixture compares generated packets from the baseline and candidate
with instrumentation on and off under a selected sequence. A successful
comparison says nothing about Bluetooth delivery or audible latency.

## Source and build provenance

The [27-input source manifest](../vds-daemon-snapshot/SOURCE.sha256)
comes from research revision `417d77e6072763bc6590948ec4fda7a850b284e5`.
Its entries match the local experimental vDS revision
`184fbdc73604647344b10a7615613ea84b97cb0b`, based on upstream
`ec531599dfdd02e14ce68efd8c0d2dcb439894a5` at `0.4.0-rc1`. The
sources retain the upstream [MIT license](../vds-daemon-snapshot/LICENSE)
and copyright notices. The original diagnostic fixtures come from research
revision `62083c59d25b001aed56d6f762391de2a1ccc8b2`. The
[generator](prepare.py) and original container recipe come from
`2f5df8666919963cb85e3aa8603d08e03536927a`.

The historical runner passed in its local container. This portable launcher
uses the same source, compiler flags and comparison sequence. Its system
libraries, compiler and generated version header can differ. The launcher
is staged for verification from a clean checkout. The separate historical
guest also used a guarded kernel module, pinned kernel and guest initramfs.
[Historical results and limits](../../../VDS-LIFECYCLE.md#full-daemon-queue-timing)

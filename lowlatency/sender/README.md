# Final FE24 sender

`final_fe24.c` is the exact generated source recovered from the qualifying
research build. It descends from the upstream PipeWire and Opus sender at
`54c543ad78e17dd957d71051a5950327c09bb499`. See the repository license and the
original project's attribution in [the upstream README](../../docs/UPSTREAM.md).
The LowLatency fork modifies this upstream sender. Its research changes
date from November and December 2026.

| Artifact | SHA-256 |
|---|---|
| Generated C in this directory | `c48b1d5ee5b6ff2ccf1d061daf39c499f841828038847cfea21fd6e4048898fc` |
| Previously measured executable | `7a2f3fa69264e6a11a713176b89a2ebd353aa2c8f2df7ffdd41b35e31b934b72` |

The historical binary reports GCC 16.2.1 (GNU 20260810). It links against
PipeWire, Opus, zlib, libm and glibc. The old build used a local container.
The Makefile captures the recorded flags and builds from the checked-in C
with GCC, pkg-config and the dependency development headers. Run
`make -C lowlatency/sender` on the build machine. Compare the resulting binary
with the historical hash and record the actual toolchain. A different binary
needs its own measurements before inheriting any release performance claim.
[Build the release package](../../docs/BUILD.md)

Final FE24 sends compact 270-byte report 0x34 over the Edge's Bluetooth HID
connection. It uses stereo Opus low delay, a 512-frame PipeWire schedule,
512-to-480 sample conversion, FE 24, prefix byte 8 set to 32, a 400 μs phase
margin and 250 μs worker polling. It observes controller report byte 65 for
feedback. The firmware's meaning for either tuning byte is still unverified.
The configurable sibling starts from this same recipe. Its independent
controls cover the FE and compact report bytes, Opus mode, pacing, polling,
fixed clock trim and telemetry. The generated C is distinct from the
qualified binary. The recipe keeps the 512-frame driver and exact
512-to-480 conversion. [Tuning controls](../../docs/TUNING.md)

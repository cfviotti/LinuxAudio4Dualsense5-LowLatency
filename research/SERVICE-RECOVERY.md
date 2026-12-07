# What the early LinuxAudio recovery tests established

On November 9, the project used isolated Linux processes, private PipeWire
graphs and fake HID endpoints to investigate how a sender could stop after a
failed write, a SteamOS audio error or a supervisor exit. These experiments
preceded the FE24 player. They produced software observations and synthetic
reports. They did not measure the controller jack or prove Bluetooth queues
were empty after a process exited.

## Shutdown and output admission

| Experiment | Observation | Boundary |
|---|---|---|
| Setup and STOP gate | The mock refused a new setup write if STOP won the gate. An already admitted setup could finish afterward. A barrier reproduced a readiness flag written after STOP. | The readiness flag alone gave no proof that new writes were permitted. The fabricated busy state did not establish a real PipeWire race. |
| Queue overflow during STOP | In the original barrier, an ordinary stop could be reported as a queue failure. The follow-on ordered STOP and overflow in one atomic transition. The synthetic test still let an in-flight block finish publication. | The test exercised the constructed interleaving. It gave no guarantee that all existing work was cancelled. |
| Loop quit error | For an injected negative return from the quit call, the original process stayed up until the fixture stopped it. The opt-in signal path exited with status 125. The graph fixture emitted 250 CRC-checked synthetic reports during the comparison. | Exit 125 identified forced termination. A quit call that never returns, a signal handler that never runs and controller cleanup remained open. |

## Process ownership and graph observations

- **Supervisor exit.** The unguarded fake worker continued producing at least
  20 CRC-valid reports after its supervisor was killed. With the parent-death
  guard, the worker was killed and reaped, the fake peer closed and the
  private sink disappeared. A separate control let the parent exit before
  the guard ran. The guard rejected the changed parent and the target did
  not start. The experiment covered a direct child. The receipt did not
  establish restoration of a physical device.
- **Observation deadlines.** The strict watchdog rejected late setup, late
  first audio and late subsequent progress in the supplied fixtures. A
  repeated one-report snapshot could still finish a short observation
  window. A blocked observer could outlast the configured deadline.
  A count and explicit coverage are needed to interpret a continuity claim.
- **Unknown is a useful result.** The follow-on graph observer distinguished
  a successful empty graph from an unavailable or malformed reply. Under
  injected cleanup failure the supervisor kept the child handle for its
  caller. A single graph read established neither durable sink removal nor
  what happened to audio below the host graph.

## Sources and reproduction

The catalog pins the reviewed source, runners and independent reviews
against the original Git objects. It also bundles two small exact source
copies for inspection. The original integration suites depended on a
specific private PipeWire/Opus lab image, generated sender inputs and
Linux process features. A release checkout does not reconstruct that
entire environment. The original notes record that limitation alongside
the selected passing controls.

| Selected source | What to inspect |
|---|---|
| [Parent-death guard](archive/analysis/linuxaudio-parent-death-private-lab/pdeath_exec.c) | Checks the expected parent on either side of registering the death signal, then executes the fake worker. |
| [Three-state graph observer](archive/analysis/linuxaudio-supervisor-conservative-lab/graph_observer.py) | Successful empty results, named nodes and failed observations follow different paths. It is a historical test helper for the old research output. |

```sh
python3 -B research/methods/catalog.py find SERVICE-RECOVERY
python3 -B research/methods/catalog.py show early-linuxaudio-supervisor-parent-death
```

The current release has its own service and ownership checks. Its
verification procedure separately covers an unreadable graph, lost output,
replacement sender, and a child whose teardown could not be confirmed.
[Release checks](../docs/RELEASE-CHECKLIST.md)

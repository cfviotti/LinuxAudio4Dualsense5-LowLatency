"""Generate probes and analyze saved stereo captures or window metadata."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
import sys
import wave

from channel_calibration import calibration_probe, channel_check
import qualification
import score
import waveform
import wav_capture


def qualification_sources(verification):
    expected = verification.get("research_method_sha256") if isinstance(verification, dict) else None
    if not isinstance(expected, dict):
        raise ValueError("Generate an archive verification receipt that records the qualification source hashes.")
    # Check the modules actually imported by this process.
    paths = {"replay.py": __file__, "qualification.py": qualification.__file__,
             "score.py": score.__file__, "waveform.py": waveform.__file__, "wav_capture.py": wav_capture.__file__}
    actual = {name: sha256(Path(path).read_bytes()).hexdigest() for name, path in paths.items()}
    if any(expected.get(name) != digest for name, digest in actual.items()):
        raise ValueError("Qualification source differs from the verified package. Run its extracted copy.")
    return actual


def expected_recorder_source(verification):
    inputs = verification.get("recorder_inputs_sha256")
    if not isinstance(inputs, dict):
        raise ValueError("Generate a verification receipt that records the Windows recorder inputs.")
    for name in ("EdgeWasapiCapture.cs", "wasapi_stream.py"):
        if sha256((wav_capture.HARNESS / name).read_bytes()).hexdigest() != inputs.get(name):
            raise ValueError("Windows recorder source differs from the verified package. Run its extracted copy.")
    sys.path.insert(0, str(wav_capture.HARNESS))
    try:
        from wasapi_stream import generated_source
        return sha256(generated_source()).hexdigest()
    finally:
        sys.path.pop(0)


def write_wav(path, pcm):
    with path.open("xb") as file, wave.open(file, "wb") as output:
        output.setparams((2, 2, 48000, 0, "NONE", "not compressed"))
        output.writeframes(pcm)


def trace_incidents(capture, trace):
    """Find retained sender windows that overlap each bounded Edge event onset."""
    generation = capture.get("host_clock_generation")
    if not generation or generation != trace.get("generation"):
        raise ValueError("Choose window data and a packet trace from the same audio service session.")
    rows = trace.get("rows")
    windows = capture.get("windows")
    if not isinstance(rows, list) or not isinstance(windows, list):
        raise ValueError("Expected a packet trace and a Harness window export.")
    sender = [row for row in rows if row["kind"] == "sender" and row.get("window_ms", 0) > 0]
    candidates = []
    missing = 0
    for window in windows:
        events = window.get("gap_comparison", {}).get("edge_events", [])
        timings = {timing["edge_event_index"]: timing["onset_deck_ns"]
                   for timing in window.get("edge_event_timing", [])}
        for index, event in enumerate(events):
            if index not in timings:
                missing += 1
                continue
            lo, hi = timings[index]
            overlapping = [row["id"] for row in sender
                           if (row["sample_ms"] - row["window_ms"]) * 1_000_000 <= hi
                           and (row["sample_ms"] + 1) * 1_000_000 >= lo]
            candidates.append({"window_end_s": window["t_s"], "edge_event": event,
                               "onset_deck_ns": [lo, hi], "sender_window_ids": overlapping})
    return {"recording": capture.get("recording"), "host_clock_generation": generation,
            "sender_windows": sender, "candidates_without_host_bounds": missing,
            "listening_markers": [row for row in rows if row["kind"] == "heard_cut"],
            "timed_edge_candidates": candidates}


def main():
    parser = ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    probe_command = actions.add_parser("probe")
    probe_command.add_argument("output", type=Path)
    probe_command.add_argument("--probe", choices=("program", "reference"), default="program")
    probe_command.add_argument("--level-db", type=int, choices=(-34, -30, -26, -22), default=-30)
    score_command = actions.add_parser("score")
    score_command.add_argument("input", type=Path)
    score_command.add_argument("--context", type=int, metavar="ID",
                               help="select windows labeled with one observed capture context")
    score_command.add_argument("--duration", type=int, metavar="SECONDS",
                               help="score a fixed span of up to 480 seconds")
    score_command.add_argument("--settle", type=float, default=0, metavar="SECONDS",
                               help="allow this much time to reach the first fully timed window")
    gameplay_command = actions.add_parser("gameplay", help="compare the marked phases in one Harness export")
    gameplay_command.add_argument("input", type=Path)
    trace_command = actions.add_parser("trace-incidents", help="compare Edge event onsets and retained host write windows")
    trace_command.add_argument("input", type=Path)
    trace_command.add_argument("--trace", type=Path, required=True)
    qualify_command = actions.add_parser("qualify", help="check one recorded FE24 endurance run against a verified archive")
    qualify_command.add_argument("input", type=Path)
    qualify_command.add_argument("--verification", type=Path, required=True,
                                 help="JSON receipt from the source-based archive verifier")
    qualify_command.add_argument("--scan", choices=qualification.SCAN_STATES, default="ordinary",
                                 help="require ordinary scanning or a confirmed page-scan hold throughout the scored interval")
    qualify_command.add_argument("--public-summary", action="store_true",
                                 help="print the verdict, aggregate measurements and verified build identity")
    match_command = actions.add_parser("match", help="match a 44.1 or 48 kHz stereo PCM WAV")
    match_command.add_argument("input", type=Path)
    match_command.add_argument("--start", type=int, default=0, metavar="SECONDS")
    match_command.add_argument("--duration", type=int, required=True, metavar="SECONDS")
    match_command.add_argument("--probe", choices=("program", "reference"), default="program")
    match_command.add_argument("--level-db", type=int, choices=(-34, -30, -26, -22), default=-30)
    match_command.add_argument("--window-ms", type=int, choices=(250, 500, 750), default=500)
    match_command.add_argument("--windows", type=Path, help="write the complete window metadata to a new JSON file")
    calibration_source = actions.add_parser("calibration-probe", help="generate a direct stereo calibration WAV")
    calibration_source.add_argument("output", type=Path)
    calibration_check = actions.add_parser("calibrate", help="check channel order and skew in a direct stereo capture")
    calibration_check.add_argument("input", type=Path)
    args = parser.parse_args()
    try:
        if args.action == "probe":
            _, _, pcm = waveform.probe(waveform.normalize_options({"probe": args.probe, "level_db": args.level_db}))
            write_wav(args.output, pcm)
            return
        if args.action == "calibration-probe":
            write_wav(args.output, calibration_probe())
            return
        if args.action == "calibrate":
            print(json.dumps(channel_check(args.input), indent=2))
            return
        if args.action == "gameplay":
            raw = args.input.read_bytes()
            result = score.gameplay(json.loads(raw))
            print(json.dumps(result | {"window_export_sha256": sha256(raw).hexdigest()}, indent=2))
            return
        if args.action == "trace-incidents":
            capture = json.loads(args.input.read_bytes())
            trace = json.loads(args.trace.read_bytes())
            try:
                result = trace_incidents(capture, trace)
            except (AttributeError, KeyError, TypeError) as error:
                raise ValueError("The trace or Harness window data has an invalid incident record.") from error
            print(json.dumps(result, indent=2))
            return
        if args.action == "qualify":
            raw = args.input.read_bytes()
            verification_raw = args.verification.read_bytes()
            verification = json.loads(verification_raw)
            methods = qualification_sources(verification)
            recorder = expected_recorder_source(verification)
            _, _, pcm = waveform.probe(waveform.normalize_options({"probe": "program", "level_db": -30}))
            result = qualification.qualify(json.loads(raw), verification, expected_probe=sha256(pcm).hexdigest(),
                                           expected_recorder=recorder, scan=args.scan)
            if args.public_summary:
                result = qualification.public_summary(result)
            else:
                result["window_export_sha256"] = sha256(raw).hexdigest()
            print(json.dumps(result | {"verification_receipt_sha256": sha256(verification_raw).hexdigest(),
                                       "qualification_method_sha256": methods}, indent=2))
            return 0 if result["checks_met"] else 1
        if args.action == "match":
            data = wav_capture.match_wav(args.input, settings={"probe": args.probe, "level_db": args.level_db,
                                                                "window_ms": args.window_ms},
                                         start_seconds=args.start, duration_seconds=args.duration)
            if args.windows:
                with args.windows.open("x") as output:
                    json.dump(data, output, indent=2, allow_nan=False)
                    output.write("\n")
        else:
            data = json.loads(args.input.read_text())
        rows = data["windows"]
        context = None
        if args.action == "score" and args.context is not None:
            context = next((item for item in data.get("capture_context", ()) if item["id"] == args.context), None)
            if context is None:
                raise ValueError("The selected capture context is unavailable in this export.")
            rows = [row for row in rows if row.get("capture_context_id") == args.context]
            if not rows:
                raise ValueError("No waveform windows were saved for that capture context.")
        duration = data["duration_seconds"] if args.duration is None else args.duration
        settle = args.settle if args.action == "score" else 0
        if not isfinite(settle) or settle < 0:
            raise ValueError("The settling allowance must be a finite, non-negative number.")
        result = score.scored(rows, settle_s=settle, duration_s=duration)
        result["export_duration_seconds"] = data["duration_seconds"]
        if context is not None:
            result["capture_context"] = context
        elif "capture_context" in data:
            contexts = data["capture_context"]
            result["capture_context_count"] = contexts[-1]["id"] if contexts else 0
            result["capture_context_truncated"] = data["capture_context_truncated"]
        if "timing_basis" in data:
            result["timing_basis"] = data["timing_basis"]
        print(json.dumps(result, indent=2))
    except (OSError, ValueError, RuntimeError, wave.Error) as error:
        parser.error(str(error))


if __name__ == "__main__":
    raise SystemExit(main())

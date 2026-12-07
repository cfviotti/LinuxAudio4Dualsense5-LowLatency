"""Generate probes and analyze saved stereo captures or window metadata."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
import wave

from channel_calibration import calibration_probe, channel_check
from qualification import qualify
from score import scored
from waveform import normalize_options, probe
from wav_capture import match_wav


def write_wav(path, pcm):
    with path.open("xb") as file, wave.open(file, "wb") as output:
        output.setparams((2, 2, 48000, 0, "NONE", "not compressed"))
        output.writeframes(pcm)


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
    qualify_command = actions.add_parser("qualify", help="check one recorded FE24 endurance run against a verified archive")
    qualify_command.add_argument("input", type=Path)
    qualify_command.add_argument("--verification", type=Path, required=True,
                                 help="JSON receipt from the source-based archive verifier")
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
            _, _, pcm = probe(normalize_options({"probe": args.probe, "level_db": args.level_db}))
            write_wav(args.output, pcm)
            return
        if args.action == "calibration-probe":
            write_wav(args.output, calibration_probe())
            return
        if args.action == "calibrate":
            print(json.dumps(channel_check(args.input), indent=2))
            return
        if args.action == "qualify":
            raw = args.input.read_bytes()
            verification_raw = args.verification.read_bytes()
            verification = json.loads(verification_raw)
            _, _, pcm = probe(normalize_options({"probe": "program", "level_db": -30}))
            result = qualify(json.loads(raw), verification, sha256(pcm).hexdigest())
            print(json.dumps(result | {"window_export_sha256": sha256(raw).hexdigest(),
                                       "verification_receipt_sha256": sha256(verification_raw).hexdigest()}, indent=2))
            return 0 if result["checks_met"] else 1
        if args.action == "match":
            data = match_wav(args.input, settings={"probe": args.probe, "level_db": args.level_db,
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
        result = scored(rows, settle_s=settle, duration_s=duration)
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

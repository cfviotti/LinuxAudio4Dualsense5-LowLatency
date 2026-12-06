"""Generate probes and analyze saved stereo captures or window metadata."""

from argparse import ArgumentParser
import json
from pathlib import Path
import wave

from channel_calibration import calibration_probe, channel_check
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
        result = scored(data["windows"], duration_s=data["duration_seconds"])
        if "timing_basis" in data:
            result["timing_basis"] = data["timing_basis"]
        print(json.dumps(result, indent=2))
    except (OSError, ValueError, RuntimeError, wave.Error) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()

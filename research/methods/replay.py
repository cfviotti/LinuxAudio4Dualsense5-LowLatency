"""Generate a research probe or score the published four-second metadata sample."""

from argparse import ArgumentParser
import json
from pathlib import Path
import wave

from score import scored
from waveform import probe


def main():
    parser = ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    probe_command = actions.add_parser("probe")
    probe_command.add_argument("output", type=Path)
    score_command = actions.add_parser("score")
    score_command.add_argument("input", type=Path)
    args = parser.parse_args()
    if args.action == "probe":
        _, _, pcm = probe({"probe": "program", "level_db": -30})
        with args.output.open("xb") as file, wave.open(file, "wb") as output:
            output.setparams((2, 2, 48000, 0, "NONE", "not compressed"))
            output.writeframes(pcm)
    else:
        data = json.loads(args.input.read_text())
        result = scored(data["windows"], duration_s=data["duration_seconds"])
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

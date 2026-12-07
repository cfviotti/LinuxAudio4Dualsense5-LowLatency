#!/usr/bin/env bash
set -euo pipefail

source_file=$(realpath "${1:-$HOME/.local/share/edge-audio-local/fe30-live.c}")
stage_binary=${2:-}
lab=$(dirname "$(realpath "$0")")
scratch="$HOME/.cache/edge-research/work-tmp"
install -d -m 700 "$scratch"
build=$(mktemp -d "$scratch/linuxaudio-neo34.XXXXXX")
trap 'rm -rf -- "$build"' EXIT
python3 -I -B "$lab/prepare.py" "$source_file" "$build/candidate.c"
if [[ -n $stage_binary ]]; then
    python3 -I -B "$lab/prepare.py" --isolated-trial "$source_file" "$build/trial.c"
fi
image=59895157a1717f594ec1f2404350a4c1c0b51aba40756b14691a5bb815ac048d
nice -n 19 podman run --rm --pull never --network none --cpus 1 --memory 512m --cap-drop all \
    --security-opt no-new-privileges -v "$build:/build:rw" -v "$lab:/lab:ro" "$image" \
    bash -euc '
        export TMPDIR=/build
        compile() {
            gcc -O2 -DEDGE_RESEARCH_MATCHED_SLOT -DRESEARCH_WORKER -DRESEARCH_CHUNK_DIAG \
                -DEDGE_EXPERIMENT_EXACT_RATIO -DEDGE_EXPERIMENT_SETUP_GATE \
                -DEDGE_EXPERIMENT_SETUP_COLLISION_CAS -DEDGE_EXPERIMENT_QUIT_FAIL_EXIT \
                -DEDGE_EXPERIMENT_SIGNAL_QUIT_FAIL_EXIT -DEDGE_LOCAL_PACKET_TELEMETRY \
                -I /build "$@" $(pkg-config --cflags --libs libpipewire-0.3 opus) -lz -lm -lpthread
        }
        compile /lab/probe.c -o /build/probe
        /build/probe
        if [[ -e /build/trial.c ]]; then
            compile /build/trial.c -o /build/neo34
            exit_code=0
            /build/neo34 || exit_code=$?
            [[ $exit_code == 79 ]]
        fi
    '
if [[ -n $stage_binary ]]; then
    python3 -I -B - "$build/neo34" "$stage_binary" <<'PY'
from pathlib import Path
import hashlib
import os
import sys

data = Path(sys.argv[1]).read_bytes()
fd = os.open(sys.argv[2], os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o700)
with os.fdopen(fd, 'wb') as destination:
    destination.write(data)
print(f'Uninstalled guarded trial binary SHA-256 {hashlib.sha256(data).hexdigest()}')
PY
fi

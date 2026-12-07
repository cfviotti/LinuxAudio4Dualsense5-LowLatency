#!/usr/bin/env bash
set -euo pipefail

source_file="$HOME/.local/share/edge-audio-local/fe30-live.c"
stage_binary=
if (($#)); then source_file=$1; fi
if (($# > 1)); then stage_binary=$2; fi
source_file=$(realpath "$source_file")
lab=$(dirname "$(realpath "$0")")
scratch="$HOME/.cache/edge-research/work-tmp"
install -d -m 700 "$scratch"
build=$(mktemp -d "$scratch/linuxaudio-compact-quiet.XXXXXX")
trap 'rm -rf -- "$build"' EXIT
python3 -I -B "$lab/prepare.py" "$source_file" "$build/candidate.c" --probe "$build/probe.c"
if [[ -n $stage_binary ]]; then
    python3 -I -B "$lab/prepare.py" "$source_file" "$build/trial.c" --isolated-trial
fi
image=59895157a1717f594ec1f2404350a4c1c0b51aba40756b14691a5bb815ac048d
nice -n 19 podman run --rm --pull never --network none --cpus 1 --memory 512m --cap-drop all \
    --security-opt no-new-privileges -v "$build:/build:rw" "$image" \
    bash -euc '
        export TMPDIR=/build
        compile() {
            gcc -O2 -DEDGE_RESEARCH_MATCHED_SLOT -DRESEARCH_WORKER -DRESEARCH_CHUNK_DIAG \
                -DEDGE_EXPERIMENT_EXACT_RATIO -DEDGE_EXPERIMENT_SETUP_GATE \
                -DEDGE_EXPERIMENT_SETUP_COLLISION_CAS -DEDGE_EXPERIMENT_QUIT_FAIL_EXIT \
                -DEDGE_EXPERIMENT_SIGNAL_QUIT_FAIL_EXIT -DEDGE_LOCAL_PACKET_TELEMETRY \
                "$@" $(pkg-config --cflags --libs libpipewire-0.3 opus) -lz -lm -lpthread
        }
        compile -DEDGE_REPRIME_PHASE_TEST /build/probe.c -o /build/probe
        for report in 34 35; do
            printf "Compact report 0x%s: " "$report"
            EDGE_AUDIO_REPRIME_QUIET_MS=82 /build/probe /build/fe /build/reprime 82 "$report"
        done
        if [[ -e /build/trial.c ]]; then
            compile /build/trial.c -o /build/edge-compact-quiet
            code=0
            /build/edge-compact-quiet || code=$?
            [[ $code == 79 ]]
            code=0
            EDGE_AUDIO_NEO34_TRIAL=1 EDGE_AUDIO_HEADSET_REPORT=neo35 EDGE_AUDIO_NEO34_UPPER_FE=0 \
                EDGE_AUDIO_REPRIME_FILE=/unused /build/edge-compact-quiet || code=$?
            [[ $code == 79 ]]
        fi
    '
if [[ -n $stage_binary ]]; then
    python3 -I -B - "$build/edge-compact-quiet" "$stage_binary" <<'PY'
from pathlib import Path
import hashlib
import os
import sys

data = Path(sys.argv[1]).read_bytes()
fd = os.open(sys.argv[2], os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o700)
with os.fdopen(fd, 'wb') as destination:
    destination.write(data)
print(f'Uninstalled guarded compact quiet sender SHA-256 {hashlib.sha256(data).hexdigest()}')
PY
fi

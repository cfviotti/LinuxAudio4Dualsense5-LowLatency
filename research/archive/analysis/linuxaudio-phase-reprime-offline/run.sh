#!/usr/bin/env bash
set -euo pipefail
source_file=${1:-$HOME/.local/share/edge-audio-local/fe30-live.c}
source_file=$(realpath "$source_file")
lab=$(dirname "$(realpath "$0")")
analysis=$(dirname "$lab")
scratch="$HOME/.cache/edge-research/work-tmp"
install -d -m 700 "$scratch"
build=$(mktemp -d "$scratch/linuxaudio-phase-reprime.XXXXXX")
trap 'rm -rf -- "$build"' EXIT
python3 -I -B "$lab/prepare.py" "$source_file" "$build/candidate.c"
image=59895157a1717f594ec1f2404350a4c1c0b51aba40756b14691a5bb815ac048d
podman run --rm --pull never --network none --cpus 2 --memory 1g --cap-drop all \
    --security-opt no-new-privileges -v "$build:/build:rw" -v "$analysis:/analysis:ro" "$image" \
    bash -euc '
        export TMPDIR=/build
        printf "compiler="; gcc -dumpfullversion
        printf "libopus="; pkg-config --modversion opus
        compile() {
            gcc -O2 -DEDGE_RESEARCH_MATCHED_SLOT -DRESEARCH_WORKER -DRESEARCH_CHUNK_DIAG \
                -DEDGE_EXPERIMENT_EXACT_RATIO -DEDGE_EXPERIMENT_SETUP_GATE \
                -DEDGE_EXPERIMENT_SETUP_COLLISION_CAS -DEDGE_EXPERIMENT_QUIT_FAIL_EXIT \
                -DEDGE_EXPERIMENT_SIGNAL_QUIT_FAIL_EXIT -DEDGE_LOCAL_PACKET_TELEMETRY \
                -I /build "$@" \
                $(pkg-config --cflags --libs libpipewire-0.3 opus) -lz -lm -lpthread
        }
        compile -DEDGE_PHASE_REPRIME_TEST /analysis/linuxaudio-phase-pacing-offline/probe.c -o /build/phase
        compile /analysis/linuxaudio-reprime-offline/probe.c -o /build/reprime
        compile -DEDGE_REPRIME_PHASE_TEST /analysis/linuxaudio-reprime-offline/probe.c -o /build/combined
        /build/phase
        /build/reprime /build/fe /build/reprime-command
        /build/combined /build/fe /build/reprime-command
    '

#!/usr/bin/env bash
# Compile and run only the historical fake-socket fixtures.
set -euo pipefail
umask 077
unset LD_PRELOAD

archive=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
snapshot="$archive/analysis/vds-daemon-snapshot"
fixtures="$archive/analysis/vds-queue-age-diagnostic"
generator="$archive/analysis/vds-combined-queue-age/prepare.py"
baseline="$snapshot/src/platform/linux/vdsd.cc"
cache="${XDG_CACHE_HOME:-$HOME/.cache}/dualsense-edge-lowlatency-replay"

(
    cd -- "$archive"
    printf '%s  %s\n' \
        3a02ef65dafba1f9bcb78ba05c1af343aa48491e16744aaa162cda6010304147 "$snapshot/SOURCE.sha256" \
        dbc69c673f72dd00dee02cec6e7cb69dfb7e0f66d21603c0f454fe11e549fccf "$generator" \
        963758737ed96c752e2f234372451d2e3a6cb1b8c179b1dde11984319ad6503b "$fixtures/test.cpp" \
        45a7e2554f3198df4b93be3622e79f0340cffbfe518cb1baa683c3903b031b25 "$fixtures/wire.cpp" |
        sha256sum --check --status
    sha256sum --check --status "$snapshot/SOURCE.sha256"
)

mkdir -p -- "$cache"
work=$(mktemp -d "$cache/vds-queue-age.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
cd -- "$work"

timeout 30s cmake "-DVDS_SOURCE_DIR=$snapshot" "-DVDS_BUILD_INFO_HEADER=$work/vds_build_info.hh" \
    -P "$snapshot/cmake/generate_build_info.cmake"
python3 -I -B "$generator" "$baseline" "$work/candidate.cc"
printf '%s  %s\n' 3a0ed826670c63de832593d47d1929bc3b114616ce5e2476e30bb422f0ebaed2 candidate.cc |
    sha256sum --check --status

# The historical fixtures assumed the writable container mount was /work.
sed 's|"/work/fixture\.log"|"fixture.log"|' "$fixtures/test.cpp" > test.cpp
sed 's|"/work/wire\.log"|"wire.log"|' "$fixtures/wire.cpp" > wire.cpp

sources=(
    "$snapshot/src/vds_protocol.cc"
    "$snapshot/src/platform/linux/vds_bt.cc"
    "$snapshot/src/vds_log.cc"
    "$snapshot/src/platform/linux/vds_io.cc"
    "$snapshot/src/vdsd_common.cc"
    "$snapshot/src/vds_common.cc"
)

compile_fixture() {
    timeout 120s nice -n 15 g++ -std=c++20 -O1 -ffunction-sections -fdata-sections \
        -I"$work" -I"$snapshot/include" -I"$snapshot/src" -I"$snapshot/src/platform/linux" \
        "-DVDSD_SOURCE=\"$1\"" "$2" "${sources[@]}" \
        -Wl,--gc-sections -Wl,--wrap=send -lopus -lbluetooth -o "$3"
}

compile_fixture "$work/candidate.cc" test.cpp metric-test
timeout 20s ./metric-test on metric-on.bin
timeout 20s ./metric-test off metric-off.bin
cmp metric-on.bin metric-off.bin

for mode in baseline candidate; do
    source="$baseline"
    if [[ "$mode" == candidate ]]; then
        source="$work/candidate.cc"
    fi
    compile_fixture "$source" wire.cpp "wire-$mode"
    timeout 20s "./wire-$mode" 0 "$mode-off.bin"
    timeout 20s "./wire-$mode" 1 "$mode-on.bin"
done
cmp baseline-off.bin baseline-on.bin
cmp baseline-off.bin candidate-off.bin
cmp baseline-off.bin candidate-on.bin
printf '%s\n' 'PASS: queue controls and the selected fake-socket packet sequence'

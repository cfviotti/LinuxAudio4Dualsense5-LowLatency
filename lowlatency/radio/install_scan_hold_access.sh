#!/usr/bin/env bash
# Prepare or install a fixed privileged helper for the Classic scan diagnostic.
set -euo pipefail
unset LD_PRELOAD
umask 077

mode="${1:---check}"
if (( $# > 1 )) || [[ "$mode" != --check && "$mode" != --install && "$mode" != --remove ]]; then
    printf 'Usage: bash %s [--check|--install|--remove]\n' "${0##*/}" >&2
    exit 2
fi
if [[ "$(/usr/bin/id -un)" != deck ]]; then
    printf 'Run this from the Deck user account.\n' >&2
    exit 1
fi

root_installer="$(/usr/bin/cat <<'INSTALL'
export LC_ALL=C
main_sudoers=/etc/sudoers
directory=/etc/sudoers.d
# Included files are sorted lexically. Apply this after the stock wheel rules.
policy=$directory/zz-edge-audio-scan-hold
helper=/etc/edge-audio-scan-hold

# Validation uses disposable local files. Installation stages on /etc for
# atomic, no-overwrite activation.
if [ "$1" = --check ]; then
    directory=${XDG_RUNTIME_DIR:-/tmp}
fi
rule_stage=$(/usr/bin/mktemp "$directory/.edge-scan-policy.XXXXXX")
helper_stage=
new_policy=
new_helper=
phase=staging
cleanup() {
    status=$?
    if [ "$status" -ne 0 ]; then
        printf 'Edge scan grant failed during %s (status %s).\n' "$phase" "$status" >&2
    fi
    [ -z "$new_policy" ] || /usr/bin/rm -f -- "$policy"
    [ -z "$new_helper" ] || /usr/bin/rm -f -- "$helper"
    /usr/bin/rm -f -- "$rule_stage"
    [ -z "$helper_stage" ] || /usr/bin/rm -f -- "$helper_stage"
}
trap cleanup EXIT
trap 'exit 1' HUP INT TERM
helper_stage=$(/usr/bin/mktemp "$directory/.edge-scan-helper.XXXXXX")

/usr/bin/cat >"$helper_stage" <<'HELPER'
#!/usr/bin/sh
set -eu
cd /
unit=edge-classic-page-scan-hold.service
case "$#" in
    1) ;;
    *) exit 64 ;;
esac
case "$1" in
    verify) printf '%s\n' 'Edge scan access ready'; exit 0 ;;
    stop) exec /usr/bin/env -i /usr/bin/systemctl stop "$unit" ;;
    30|205|520) ;;
    *) exit 64 ;;
esac
exec /usr/bin/env -i /usr/bin/systemd-run --quiet --pipe --wait \
    --collect --no-ask-password "--unit=$unit" --property=Type=exec \
    "--property=RuntimeMaxSec=${1}s" --property=TimeoutStartSec=8s \
    --property=TimeoutStopSec=8s \
    '--property=ExecStartPre=/usr/bin/hciconfig hci0 noscan' \
    '--property=ExecStopPost=/usr/bin/btmgmt -i hci0 connectable off' /usr/bin/cat
HELPER

/usr/bin/cat >"$rule_stage" <<'SUDOERS'
# Edge audio Classic Bluetooth diagnostics for the local Deck account.
deck ALL=(root) NOPASSWD: NOSETENV: /etc/edge-audio-scan-hold verify, /etc/edge-audio-scan-hold stop, /etc/edge-audio-scan-hold 30, /etc/edge-audio-scan-hold 205, /etc/edge-audio-scan-hold 520
SUDOERS

/usr/bin/sh -n "$helper_stage"
/usr/bin/chmod 0755 "$helper_stage"
/usr/bin/chmod 0440 "$rule_stage"
/usr/bin/visudo -c -f "$rule_stage"
if [ "$1" = --check ]; then
    [ "$("$helper_stage" verify)" = 'Edge scan access ready' ]
    for rejected in bogus '30 205' ''; do
        if "$helper_stage" "$rejected" >/dev/null 2>&1; then exit 1; fi
    done
    if "$helper_stage" verify extra >/dev/null 2>&1; then exit 1; fi
    printf '%s\n' 'Offline checks passed. Nothing was installed.'
    exit 0
fi

# SteamOS ships secure root-owned includes with owner-write enabled.
# Check syntax/ownership across that tree and exact modes on our files below.
phase=current-policy-check
/usr/bin/visudo -c -O -f "$main_sudoers" >/dev/null
check_existing() {
    path=$1
    source=$2
    mode=$3
    if [ -L "$path" ] || [ ! -f "$path" ] ||
       [ "$(/usr/bin/stat -c '%u:%g:%a' -- "$path")" != "0:0:$mode" ] ||
       ! /usr/bin/cmp -s -- "$path" "$source"; then
        printf 'Unexpected existing file at %s. No existing files were changed.\n' "$path" >&2
        exit 1
    fi
}
phase=activate-owned-files
if [ -e "$helper" ] || [ -L "$helper" ]; then check_existing "$helper" "$helper_stage" 755; fi
if [ -e "$policy" ] || [ -L "$policy" ]; then check_existing "$policy" "$rule_stage" 440; fi
if [ "$1" = --remove ]; then
    phase=remove-owned-files
    case "$(/usr/bin/systemctl show -p ActiveState --value edge-classic-page-scan-hold.service)" in
        inactive|failed) ;;
        *) printf 'End the current page scan hold before removing access.\n' >&2; exit 1 ;;
    esac
    /usr/bin/rm -f -- "$policy" "$helper"
    /usr/bin/visudo -c -O -f "$main_sudoers" >/dev/null
    printf 'Removed the scoped Edge audio diagnostic grant.\n'
    exit 0
fi
if [ ! -e "$helper" ]; then
    /usr/bin/ln -- "$helper_stage" "$helper"
    new_helper=1
fi
if [ ! -e "$policy" ]; then
    /usr/bin/ln -- "$rule_stage" "$policy"
    new_policy=1
fi
check_existing "$helper" "$helper_stage" 755
check_existing "$policy" "$rule_stage" 440
phase=activated-policy-check
report=$(/usr/bin/visudo -c -O -f "$main_sudoers")
if ! printf '%s\n' "$report" | /usr/bin/grep -Fxq "$policy: parsed OK"; then
    printf '%s\n' 'The new rule was not included by sudo. Installation rolled back.' >&2
    exit 1
fi
phase=effective-rule-check
if [ "$(/usr/bin/runuser -u deck -- /usr/bin/sudo -kn -- "$helper" verify)" != 'Edge scan access ready' ]; then
    printf '%s\n' 'The scoped rule was not effective. Installation rolled back.' >&2
    exit 1
fi
new_helper=
new_policy=
printf '%s\n' 'Installed and verified the bounded Edge audio diagnostic grant.'
INSTALL
)"
if [[ "$mode" == --check ]]; then
    /usr/bin/sh -eu -c "$root_installer" edge-scan-install --check
else
    if [[ ! -t 0 ]]; then
        printf 'Run this action in a terminal for the administrator prompt.\n' >&2
        exit 1
    fi
    log_dir="${XDG_STATE_HOME:-$HOME/.local/state}/edge-audio/admin"
    /usr/bin/mkdir -p -- "$log_dir"
    log=$(/usr/bin/mktemp "$log_dir/scan-grant.XXXXXX.log")
    printf 'Installer output: %s\n' "$log"
    if ! /usr/bin/sudo -- /usr/bin/sh -eu -c "$root_installer" edge-scan-install "$mode" \
            2>&1 | /usr/bin/tee -- "$log"; then
        printf 'Edge scan grant was not verified. See the installer output above.\n' >&2
        exit 1
    fi
fi

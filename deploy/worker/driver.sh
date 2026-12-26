#!/usr/bin/env bash
# Solvio single-slot Linux worker. Never evaluate user data as a command.
set -euo pipefail
umask 077
cd -- "$(dirname -- "$0")"
root=$(pwd -P)
[[ "$root" =~ ^/[a-zA-Z0-9_./-]+$ ]]
engine=$1 image=$2 action=$3 key=$4 checksum=$5 device=$6
[[ "$engine" == docker || "$engine" == podman ]]
[[ "$image" =~ ^sha256:[0-9a-f]{64}$ && "$key" =~ ^[0-9a-f]{32}$ ]]
[[ "$checksum" =~ ^[0-9a-f]{64}$ && "$device" =~ ^(cpu|[0-9]+)$ ]]
mkdir -p jobs
exec 9>jobs/lock
flock -w 5 9 || exit 75
pool=$(printf %s "$root" | sha256sum | cut -c1-16)
name="solvio-$pool-$key"
job="jobs/$key"
function busy() {
    local names
    names=$("$engine" ps -a --filter "label=solvio.pool=$pool" --format '{{.Names}}') || exit 75
    # Completed but unreconciled jobs do not occupy a running slot.
    local other state
    for other in $names; do
        if [[ "$other" != "$name" ]]; then
            state=$("$engine" inspect --format '{{.State.Status}}' "$other") || exit 75
            if [[ "$state" != exited && "$state" != stopped ]]; then return 0; fi
        fi
    done
    return 1
}
function check_gpu() {
    [[ "$device" == cpu ]] && return 0
    local use
    use=$(nvidia-smi -i "$device" --query-compute-apps=pid --format=csv,noheader) || return 1
    [[ -z "$use" ]]
}
function matches() {
    [[ "$(cat "$job/binding")" == "$image $checksum $device" ]]
}
function retire() {
    "$engine" rm "$name" >/dev/null
    rm -f -- "$job/input"
}
function finish() {
    printf '%s\n' "$1" >"$job/state.tmp"
    mv "$job/state.tmp" "$job/state"
}
function cached() {
    cat "$job/state"
    if grep -qx complete "$job/state"; then cat "$job/result"; fi
    exit 0
}
if [[ "$action" == probe ]]; then
    "$engine" image inspect "$image" >/dev/null
    if busy || ! check_gpu; then echo busy; else echo ready; fi
    exit 0
fi
[[ "$action" =~ ^(submit|lookup|cancel)$ ]]
if [[ -f "$job/binding" ]]; then matches || exit 65; fi
if [[ -f "$job/state" ]]; then
    # A crash between persisting a result and removing the container must
    # never start another copy or leave the numeric input behind after ACK.
    if [[ -f "$job/input" ]]; then
        existing=$("$engine" ps -a --filter "name=^/$name$" --format '{{.Names}}')
        if [[ "$existing" == "$name" ]]; then retire; else rm -f -- "$job/input"; fi
    fi
    cached
fi
if [[ ! -f "$job/binding" ]]; then
    if [[ "$action" == lookup ]]; then echo absent; exit 0; fi
    mkdir -p "$job"
    echo "$image $checksum $device" >"$job/binding.tmp"
    mv "$job/binding.tmp" "$job/binding"
fi
existing=$("$engine" ps -a --filter "name=^/$name$" --format '{{.Names}}')
if [[ "$existing" == "$name" ]]; then
    [[ "$("$engine" inspect --format '{{index .Config.Labels "solvio.input"}}' "$name")" == "$checksum" ]]
    state=$("$engine" inspect --format '{{.State.Status}}' "$name")
    if [[ "$state" == exited || "$state" == stopped ]]; then
        if [[ -f "$job/stopping" ]]; then
            finish cancelled
        elif [[ "$("$engine" inspect --format '{{.State.ExitCode}}' "$name")" == 0 ]]; then
            "$engine" logs "$name" >"$job/result.tmp" 2>"$job/log"
            mv "$job/result.tmp" "$job/result"
            finish complete
        else
            finish failed
        fi
        retire
        cached
    fi
    if [[ "$action" == cancel || -f "$job/stopping" ]]; then
        touch "$job/stopping"
        if [[ "$state" != created ]]; then "$engine" stop -t 3 "$name" >/dev/null; fi
        finish cancelled
        retire
        cached
    fi
    if [[ "$state" != created ]]; then echo running; exit 0; fi
elif [[ -f "$job/started" ]]; then
    echo missing
    exit 0
elif [[ "$action" == cancel ]]; then
    finish cancelled
    rm -f -- "$job/input" "$job/part"
    cached
elif [[ "$action" == lookup ]]; then
    echo absent
    exit 0
else
    if busy || ! check_gpu; then echo busy; exit 0; fi
    # Bounded gzip stream, checked before it is mounted into the fixed program.
    gzip -dc | head -c 14000001 >"$job/part"
    test "$(wc -c <"$job/part")" -le 14000000
    echo "$checksum  $job/part" | sha256sum -c --status -
    chmod 444 "$job/part"
    mv "$job/part" "$job/input"
    gpu=()
    if [[ "$device" != cpu ]]; then
        if [[ "$engine" == docker ]]; then gpu=(--gpus "device=$device")
        else gpu=(--device "nvidia.com/gpu=$device"); fi
    fi
    # The mount is a private, single-job copy. SELinux hosts require a
    # container-specific label even though the file is read-only.
    mount_mode=ro
    if [[ -e /sys/fs/selinux/enforce ]]; then mount_mode=ro,Z; fi
    "$engine" create --name "$name" --label "solvio.input=$checksum" --label "solvio.pool=$pool" \
        --network none --read-only --cap-drop ALL --security-opt no-new-privileges \
        --cpus 1 --memory 768m --pids-limit 96 --tmpfs /tmp:rw,nosuid,nodev,size=128m \
        --volume "$root/$job/input:/input.json:$mount_mode" --pull never "${gpu[@]}" "$image" >/dev/null
fi
touch "$job/started"
"$engine" start "$name" >/dev/null
echo running

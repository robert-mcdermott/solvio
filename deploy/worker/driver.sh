#!/usr/bin/env bash
# Solvio single-slot Linux worker. Never evaluate user data as a command.
set -euo pipefail
umask 077
cd -- "$(dirname -- "$0")"
root=$(pwd -P)
[[ "$root" =~ ^/[a-zA-Z0-9_./-]+$ ]]
engine=$1 image=$2 action=$3 key=$4 checksum=$5 device=$6
# Only the private agent file sets these. The server names the kind and nothing else.
kind=${7:-numeric} cpus=${8:-1} memory=${9:-768} seconds=${10:-120} runtime=${11:-default}
[[ "$engine" == docker || "$engine" == podman ]]
[[ "$image" =~ ^sha256:[0-9a-f]{64}$ && "$key" =~ ^[0-9a-f]{32}$ ]]
[[ "$checksum" =~ ^[0-9a-f]{64}$ && "$device" =~ ^(cpu|[0-9]+)$ ]]
[[ "$kind" == numeric || ( "$kind" == code && "$device" == cpu ) ]]
[[ "$cpus" =~ ^[0-9]{1,2}$ && "$memory" =~ ^[0-9]{3,6}$ && "$seconds" =~ ^[0-9]{2,4}$ ]]
[[ "$runtime" =~ ^[a-z][a-z0-9-]{0,31}$ ]]
# Stored files that this job reads, by checksum. The agent has fetched and checked them.
files=("${@:12}")
for file in ${files[@]+"${files[@]}"}; do
    [[ "$kind" == code && "$file" =~ ^[0-9a-f]{64}$ ]] || exit 65
done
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
# The program has its own timer. This is the clock it cannot reach.
function overdue() {
    [[ ! -f "$1/started" ]] || (( $(date +%s) - $(stat -c %Y "$1/started") > $2 + 60 ))
}
if [[ "$action" == reap ]]; then
    names=$("$engine" ps --filter "label=solvio.pool=$pool" --filter "label=solvio.kind=code" --format '{{.Names}}')
    for name in $names; do
        job="jobs/${name##*-}"
        limit=$("$engine" inspect --format '{{index .Config.Labels "solvio.seconds"}}' "$name") || continue
        if overdue "$job" "$limit"; then
            "$engine" rm -f "$name" >/dev/null
            if [[ -d "$job" ]]; then rm -f -- "$job/input"; finish failed; fi
        fi
    done
    echo ready
    exit 0
fi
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
    if [[ "$state" != created ]]; then
        if [[ "$kind" == code ]] && overdue "$job" "$seconds"; then
            "$engine" kill "$name" >/dev/null || true
            "$engine" wait "$name" >/dev/null
            finish failed
            retire
            cached
        fi
        echo running
        exit 0
    fi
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
    mounts=()
    for file in ${files[@]+"${files[@]}"}; do
        # An engine would make an empty folder in place of a missing file.
        [[ -f "files/$file" && ! -L "files/$file" ]] || exit 65
        # Later jobs share the copy, so its label can't belong to one container.
        mounts+=(--volume "$root/files/$file:/files/$file:${mount_mode/Z/z}")
    done
    limits=(--cpus 1 --memory 768m --pids-limit 96 --tmpfs /tmp:rw,nosuid,nodev,size=128m)
    if [[ "$kind" == code ]]; then
        # Scratch space counts toward memory. The log carries the reply, so bound it too.
        scratch=$(( memory / 2 > 1024 ? 1024 : memory / 2 ))
        limits=(--cpus "$cpus" --memory "${memory}m" --memory-swap "${memory}m" --pids-limit 256
            --tmpfs /tmp:rw,nosuid,nodev,size=256m,mode=1777
            --tmpfs "/work:rw,nosuid,nodev,size=${scratch}m,mode=1777"
            --ulimit core=0:0 --ulimit nofile=1024:1024 --hostname solvio --user 65532:65532
            --env "SOLVIO_SECONDS=$seconds" --env "SOLVIO_CPUS=$cpus" --log-opt max-size=64m
            --label solvio.kind=code --label "solvio.seconds=$seconds")
        if [[ "$engine" == docker ]]; then limits+=(--log-driver json-file)
        else limits+=(--log-driver k8s-file); fi
        # A missing runtime stops the job here. Never retry with another one.
        if [[ "$runtime" != default ]]; then limits+=(--runtime "$runtime"); fi
    fi
    "$engine" create --name "$name" --label "solvio.input=$checksum" --label "solvio.pool=$pool" \
        --network none --read-only --cap-drop ALL --security-opt no-new-privileges "${limits[@]}" \
        --volume "$root/$job/input:/input.json:$mount_mode" ${mounts[@]+"${mounts[@]}"} --pull never ${gpu[@]+"${gpu[@]}"} "$image" >/dev/null
fi
touch "$job/started"
# Podman leaves a monitor process behind. It must not inherit the lock, or every
# later lookup and stop would wait for the container to end.
"$engine" start "$name" >/dev/null 9>&-
echo running

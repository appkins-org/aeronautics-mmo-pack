#!/usr/bin/env bash
# Pre-generate terrain on every pod of one shard with Chunky, a few pods at a time.
#
#   scripts/pregen.sh                              # overworld, radius 5000, 4 at a time
#   SHARD=end WORLD=minecraft:the_end RADIUS=1000 PARALLEL=1 scripts/pregen.sh
#   BORDER=1 scripts/pregen.sh                     # also set the world border when done
#
# A pod frees its place only when its task has finished, which can take hours. Stopping
# the script does not stop Chunky; run it again to pick the tasks up, also after a pod
# restart. It also undoes `chunky pause` on a pod within one POLL.
set -euo pipefail

export NAMESPACE="${NAMESPACE:-mc-mmo}"
export SHARD="${SHARD:-overworld}"
export WORLD="${WORLD:-minecraft:overworld}"
export RADIUS="${RADIUS:-5000}" # blocks from 0,0 to each edge of a square
export BORDER="${BORDER:-0}"
export POLL="${POLL:-60}" # seconds
PARALLEL="${PARALLEL:-4}"

in_pod() { kubectl exec -n "$NAMESPACE" "$1" -c minecraft -- "${@:2}" </dev/null; }

# rcon-cli runs in the pod, where it already knows the password. It joins its arguments
# into ONE command, so send one command per call. Chunky's Sponge build writes its
# answers to the server log, not to RCON, so read its task file instead.
pregen() {
  local pod="$1" task line cmd misses=0
  local file="/data/config/chunky/tasks/${WORLD/://}.properties"
  local side=$((2 * ((RADIUS + 15) / 16) + 1))
  has() { grep -qx "$1" <<<"$task"; }

  while true; do
    if task="$(in_pod "$pod" sh -c "if [ -f '$file' ]; then cat '$file'; fi")"; then
      if has "radius=$RADIUS.0" && has cancelled=true &&
        (($(sed -n 's/^chunks=//p' <<<"$task") >= side * side)); then
        break
      elif has cancelled=false; then
        if ! has "radius=$RADIUS.0"; then
          echo "[$pod] has an unfinished task with another radius; finish or cancel it first" >&2
          return 1
        fi
        cmd="chunky continue $WORLD"
      else
        cmd="chunky start $WORLD square 0 0 $RADIUS"
      fi
      # Chunky ignores both commands while the task is running
      if in_pod "$pod" rcon-cli chunky quiet "$POLL" >/dev/null &&
        in_pod "$pod" rcon-cli "$cmd" >/dev/null; then
        misses=0
        line="$(in_pod "$pod" grep 'Task running' /data/logs/latest.log | tail -n 1)" || true
        echo "[$pod] ${line##*] }"
        sleep "$POLL"
        continue
      fi
    fi
    if ((++misses >= 15)); then
      echo "[$pod] no answer to $misses attempts in a row, giving up" >&2
      return 1
    fi
    sleep "$POLL"
  done
  echo "[$pod] finished: $((side * side)) chunks"
  if [[ "$BORDER" == 1 ]]; then
    in_pod "$pod" rcon-cli worldborder center 0 0
    in_pod "$pod" rcon-cli worldborder set $((RADIUS * 2))
  fi
}

if [[ "${1:-}" == --pod ]]; then
  pregen "$2"
  exit
fi

pods="$(kubectl get pods -n "$NAMESPACE" -l "mc-mmo/shard=$SHARD" -o name | sort -V)"
[[ -n "$pods" ]] || { echo "no pods with mc-mmo/shard=$SHARD in $NAMESPACE" >&2; exit 1; }
echo "==> $(wc -l <<<"$pods") $SHARD pods, $PARALLEL at a time, radius $RADIUS"
xargs -P "$PARALLEL" -I{} "$0" --pod {} <<<"${pods//pod\//}"
echo "Done."

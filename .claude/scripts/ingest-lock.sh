#!/usr/bin/env bash
# The ingest mutex. One ingestion runs at a time in this vault, whether it was
# started by the unattended drain or by a human asking for one in a session.
#
#   ingest-lock.sh acquire  [--holder NAME] [--file BASENAME] [--stale SECONDS]
#   ingest-lock.sh release  [TOKEN] [--force]
#   ingest-lock.sh refresh  [TOKEN]
#   ingest-lock.sh retarget TOKEN FILE
#   ingest-lock.sh status
#
# Why one global lock rather than one per _raw file: two ingests of *different*
# files still collide. Both edit the domain MOCs, both may register a tag in
# wiki/tags.md, both stage and commit — and Phase 5 rewrites the `## Related`
# section of notes either one might be creating. Per-file locking would prevent
# the loudest race (two runs on one file) while leaving the quiet ones that
# produce a half-written MOC or an ingest commit carrying someone else's notes.
#
# Exit codes are the contract; callers branch on them, not on the text:
#   0  acquired / released / free
#   3  held by someone else (acquire and status both report the holder)
#   5  release refused — the token does not own this lock
#
# Inside a drain run CAG_DRAIN_RUN=1 is exported, and the drain already holds
# the lock on the session's behalf. acquire returns `token=inherited` and
# release is a no-op, so the skill runs one uniform sequence in both contexts
# instead of needing to know which one it is in.

set -uo pipefail

VAULT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
LOCK="$VAULT/.claude/.ingest-drain.lock"
LOG="$VAULT/.claude/.ingest-drain.log"

# How long a lock may sit untouched before the next caller treats its holder as
# dead. Both numbers exist so a crash cannot wedge the queue forever.
#
# The drain caps its own child session at RUN_TIMEOUT=1200, so 1500 is that plus
# slack. A session holder gets longer because an interactive ingest legitimately
# pauses on a human — but not unbounded: the skill releases before it stops to
# ask anything, so a session lock older than half an hour means the session died,
# not that someone is thinking.
STALE_DRAIN=1500
STALE_SESSION=1800

stamp() { date +%FT%T; }
logline() { printf '%s  %s\n' "$(stamp)" "$1" >>"$LOG" 2>/dev/null; }

# Fields default to placeholders so a truncated info file — a crash mid-write —
# reports an unknown holder rather than an empty one that reads as "nobody".
H_HOLDER=unknown; H_PID=?; H_STARTED=?; H_FILE=?; H_STALE=$STALE_SESSION; H_TOKEN=
read_info() {
  [ -f "$LOCK/info" ] || return 1
  local k v
  while IFS='=' read -r k v; do
    case "$k" in
      holder)  H_HOLDER="$v" ;;
      pid)     H_PID="$v" ;;
      started) H_STARTED="$v" ;;
      file)    H_FILE="$v" ;;
      stale)   H_STALE="$v" ;;
      token)   H_TOKEN="$v" ;;
    esac
  done <"$LOCK/info"
  return 0
}

# Age from the info file, not the directory: refresh touches info, and mkdir
# does not update a directory's mtime when its contents change on every filesystem.
lock_age() {
  local ref="$LOCK/info" t
  [ -f "$ref" ] || ref="$LOCK"
  t="$(stat -c %Y "$ref" 2>/dev/null)" || t=""
  [ -n "$t" ] || { printf '0\n'; return; }
  printf '%s\n' "$(( $(date +%s) - t ))"
}

holder_report() {
  local age="$1"
  printf 'held by: %s (pid %s)\n' "$H_HOLDER" "$H_PID"
  printf 'started: %s (%s minutes ago)\n' "$H_STARTED" "$(( age / 60 ))"
  printf 'file:    %s\n' "$H_FILE"
  printf 'expires: reclaimable after %s minutes idle\n' "$(( H_STALE / 60 ))"
}

# holder pid started file stale token — every field explicit so retarget can
# rewrite one of them without silently resetting the start time it reports on.
write_info() {
  printf 'holder=%s\npid=%s\nstarted=%s\nfile=%s\nstale=%s\ntoken=%s\n' \
    "$1" "$2" "$3" "$4" "$5" "$6" >"$LOCK/info"
}

cmd_acquire() {
  local holder=session file="(unknown)" stale=""
  while [ $# -gt 0 ]; do
    case "$1" in
      --holder) holder="${2:-session}"; shift 2 ;;
      --file)   file="${2:-(unknown)}"; shift 2 ;;
      --stale)  stale="${2:-}"; shift 2 ;;
      *) printf 'unknown argument: %s\n' "$1" >&2; exit 1 ;;
    esac
  done
  if [ -z "$stale" ]; then
    case "$holder" in drain) stale=$STALE_DRAIN ;; *) stale=$STALE_SESSION ;; esac
  fi

  if [ -n "${CAG_DRAIN_RUN:-}" ]; then
    printf 'token=inherited\n'
    printf 'The drain run that started this session already holds the ingest lock.\n'
    exit 0
  fi

  local token="$$-$(date +%s)-${RANDOM:-0}"

  if ! mkdir "$LOCK" 2>/dev/null; then
    read_info || true
    local age; age="$(lock_age)"
    if [ "$age" -le "$H_STALE" ]; then
      printf 'LOCK HELD — do not start an ingest.\n'
      holder_report "$age"
      exit 3
    fi
    # Stale. Reclaim, then confirm the token we wrote is the one on disk: if two
    # callers reclaim at the same instant, the loser sees a foreign token here
    # and backs off instead of both proceeding.
    logline "stale lock (${age}s, holder=$H_HOLDER) reclaimed by $holder"
    rm -rf "$LOCK" 2>/dev/null
    mkdir "$LOCK" 2>/dev/null || { printf 'LOCK HELD — reclaim lost a race, try again.\n'; exit 3; }
  fi

  write_info "$holder" "$$" "$(stamp)" "$file" "$stale" "$token"
  read_info || true
  if [ "$H_TOKEN" != "$token" ]; then
    printf 'LOCK HELD — reclaim lost a race, try again.\n'
    exit 3
  fi
  printf 'token=%s\n' "$token"
  printf 'Ingest lock acquired by %s for: %s\n' "$holder" "$file"
  exit 0
}

cmd_release() {
  local token="" force=0
  while [ $# -gt 0 ]; do
    case "$1" in
      --force) force=1; shift ;;
      *) token="$1"; shift ;;
    esac
  done
  token="${token#token=}"

  # A drain run's child session must never break the lock its own parent is
  # holding — --force there would free the mutex mid-ingest and invite a second
  # run in on top of it. The guard lives here rather than in the unattended
  # permission envelope because prefix patterns cannot see a flag that arrives
  # after a positional argument.
  if [ -n "${CAG_DRAIN_RUN:-}" ] && [ "$force" -eq 1 ]; then
    printf 'Refusing --force inside a drain run: the lock belongs to the parent.\n' >&2
    exit 5
  fi

  [ "$token" = inherited ] && { printf 'Nothing to release — the lock belongs to the drain run.\n'; exit 0; }
  [ -d "$LOCK" ] || { printf 'Ingest lock already free.\n'; exit 0; }

  read_info || true
  if [ "$force" -ne 1 ] && [ "$token" != "$H_TOKEN" ]; then
    printf 'Refusing to release: this lock belongs to another run.\n' >&2
    holder_report "$(lock_age)" >&2
    printf 'Use --force only after confirming that run is dead.\n' >&2
    exit 5
  fi
  [ "$force" -eq 1 ] && logline "lock force-released (holder=$H_HOLDER file=$H_FILE)"
  rm -rf "$LOCK"
  printf 'Ingest lock released.\n'
  exit 0
}

# Long ingests exist. Touching info restarts the staleness clock so a legitimately
# slow run is never mistaken for a dead one and reclaimed mid-write.
cmd_refresh() {
  local token="${1:-}"; token="${token#token=}"
  [ "$token" = inherited ] && exit 0
  [ -d "$LOCK" ] || { printf 'Ingest lock is not held.\n' >&2; exit 3; }
  read_info || true
  [ "$token" = "$H_TOKEN" ] || { printf 'Not your lock — refresh refused.\n' >&2; exit 5; }
  touch "$LOCK/info"
  exit 0
}

# A caller that locks before it knows which file it will take — the correct order,
# since selecting outside the lock races — names the file once it has chosen.
cmd_retarget() {
  local token="${1:-}"; token="${token#token=}"
  local file="${2:-(unknown)}"
  [ "$token" = inherited ] && exit 0
  [ -d "$LOCK" ] || { printf 'Ingest lock is not held.\n' >&2; exit 3; }
  read_info || true
  [ "$token" = "$H_TOKEN" ] || { printf 'Not your lock — retarget refused.\n' >&2; exit 5; }
  write_info "$H_HOLDER" "$H_PID" "$H_STARTED" "$file" "$H_STALE" "$H_TOKEN"
  exit 0
}

cmd_status() {
  if [ ! -d "$LOCK" ]; then
    printf 'ingest lock: free\n'
    exit 0
  fi
  read_info || true
  local age; age="$(lock_age)"
  if [ "$age" -gt "$H_STALE" ]; then
    printf 'ingest lock: STALE (next acquire will reclaim it)\n'
  else
    printf 'ingest lock: held\n'
  fi
  holder_report "$age"
  exit 3
}

case "${1:-status}" in
  acquire)  shift; cmd_acquire "$@" ;;
  release)  shift; cmd_release "$@" ;;
  refresh)  shift; cmd_refresh "$@" ;;
  retarget) shift; cmd_retarget "$@" ;;
  status)   shift; cmd_status "$@" ;;
  -h|--help) sed -n '2,9p' "$0" | sed 's/^# \{0,1\}//' ;;
  *) printf 'unknown command: %s\n' "$1" >&2; exit 1 ;;
esac

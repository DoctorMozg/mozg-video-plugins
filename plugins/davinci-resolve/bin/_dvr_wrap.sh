# shellcheck shell=bash
# Shared by the dvr-* wrappers. The time limit is the last resort: a dialog freezes Resolve's
# script server, and a tool waiting on it would never come back by itself.

# Runs one dvrkit module under a time limit: dvr_exec MODULE LIMIT_SECONDS [ARGUMENT...]
# A tool that never talks to Resolve sets dvr_timeout_hint= (empty) first, so a timeout does not
# blame a dialog.
dvr_exec() {
  local module=$1 limit=$2 name=${0##*/} here=${BASH_SOURCE[0]%/*} status
  shift 2
  if ! command -v python3 >/dev/null 2>&1; then
    echo "$name: python3 is not on PATH" >&2
    return 2
  fi
  # -B: a run from a checkout or the plugin cache leaves no __pycache__ beside the sources.
  timeout -k 5 "$limit" python3 -I -B "$here/_dvr_run.py" "$module" "$@"
  status=$?
  if [[ $status -eq 124 ]]; then
    echo "$name: no result within $limit s${dvr_timeout_hint-; a dialog may be blocking Resolve}" >&2
  fi
  return "$status"
}

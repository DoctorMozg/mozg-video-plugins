#!/usr/bin/env bash
# PreToolUse entry of the guard. Bash commands that cannot reach Resolve end here, so Python
# starts only for calls the analyzer may judge; any doubt falls through to the analyzer.
set -u

here=${BASH_SOURCE[0]%/*}
[[ $here == "${BASH_SOURCE[0]}" ]] && here=.

# All of stdin; read reports failure at EOF when there is no NUL delimiter.
IFS= read -r -d '' input || true

# What shell_commands and scan_bash act on: Python and its runners, kill commands, Resolve
# programs, desktop launchers. test_guard_wiring.py fails when the analyzer acts on a command
# that this pattern lets through.
boundary='[^[:alnum:]_]'
words='(i?python|pypy)[0-9.]*|kill|pkill|killall|skill'
words="$words|uv|poetry|pipenv|pdm|hatch|rye|pyenv|conda|mamba|micromamba"
words="$words|gtk-launch|xdg-open|dex|gio"
relevant="resolve|fuscript|davinci|[.]py($boundary|\$)|(^|$boundary)($words)($boundary|\$)"

# One jq run: a lone JSON object from Bash or Monitor with a text command prints "+" and the
# command; anything else prints "-", and an input jq cannot read prints nothing.
shell_command='if length == 1 and (.[0] | type) == "object"
  and (.[0].tool_name == "Bash" or .[0].tool_name == "Monitor")
  and (.[0].tool_input | type) == "object" and (.[0].tool_input.command | type) == "string"
  then "+" + .[0].tool_input.command else "-" end'
skip=false
if command -v jq >/dev/null 2>&1; then
  if found=$(jq -rs "$shell_command" <<<"$input" 2>/dev/null) && [[ $found == +* ]]; then
    text=${found#+}
    shopt -s nocasematch
    [[ $text =~ $relevant ]] || skip=true
    shopt -u nocasematch
  fi
fi
if $skip; then
  exit 0
fi

if ! command -v python3 >/dev/null 2>&1; then
  echo "DaVinci Resolve guard: python3 is not on PATH, so this call cannot be checked" >&2
  exit 2
fi
exec python3 -I "$here/guard_main.py" <<<"$input"

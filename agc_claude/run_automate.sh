#!/usr/bin/env bash
# Runs `claude -p "<prompt>"` fully isolated inside an apptainer container.
# The container's mount namespace only contains this agc_claude directory --
# nothing else on the host filesystem is visible or reachable from inside it,
# regardless of what commands run. Must be invoked with agc_claude as $(pwd).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [ "$SCRIPT_DIR" != "$(pwd)" ]; then
  echo "run_automate.sh must be run from the agc_claude directory (cwd is $(pwd), expected $SCRIPT_DIR)" >&2
  exit 1
fi

if [ $# -lt 1 ]; then
  echo "Usage: ./run_automate.sh \"<prompt>\"" >&2
  exit 1
fi

WALL_CLOCK_TIMEOUT="${AUTOMATE_TIMEOUT:-3600}"   # seconds
# Note: apptainer's --memory/--cpus/--pids-limit require cgroup delegation
# that isn't configured on this node (openat2 .../cpu.max: no such file or
# directory), so wall-clock timeout is the only resource guard available here.

# --home isolates the container from the real $HOME, so the claude CLI can't
# see your host OAuth session and its own container-local credentials file
# goes stale with no way to interactively refresh (this is a -p/non-interactive
# run). Use a long-lived token instead: `claude setup-token` once on the host,
# then either export CLAUDE_CODE_OAUTH_TOKEN or save it to TOKEN_FILE below.
# TOKEN_FILE deliberately lives outside $SCRIPT_DIR so it is never bind-mounted
# into the container's filesystem -- only the resolved value crosses the
# boundary, via --env.
TOKEN_FILE="${CLAUDE_AUTOMATE_TOKEN_FILE:-$HOME/.config/agc-claude/oauth_token}"

if [ -n "${CLAUDE_CODE_OAUTH_TOKEN:-}" ]; then
  OAUTH_TOKEN="$CLAUDE_CODE_OAUTH_TOKEN"
elif [ -f "$TOKEN_FILE" ]; then
  OAUTH_TOKEN="$(cat "$TOKEN_FILE")"
else
  echo "No Claude auth token found. Run 'claude setup-token' and either" >&2
  echo "  export CLAUDE_CODE_OAUTH_TOKEN=<token>" >&2
  echo "or save it to $TOKEN_FILE (chmod 600)." >&2
  exit 1
fi

exec timeout "$WALL_CLOCK_TIMEOUT" apptainer exec \
  --containall \
  --home /workspace/.container/home \
  --pwd /workspace \
  --bind "$SCRIPT_DIR":/workspace \
  --env PATH=/workspace/.container/venv/bin:/workspace/.container/bin:/usr/bin:/bin \
  --env TMPDIR=/workspace/.container/tmp \
  --env CLAUDE_CODE_OAUTH_TOKEN="$OAUTH_TOKEN" \
  .container/image.sif \
  claude -p "$1"

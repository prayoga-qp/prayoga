#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
# PRAYOGA update on the server: backup, get the new version, rebuild what changed, check that it runs.
#
#   deploy/update.sh               # the usual update
#   deploy/update.sh --no-backup   # skip the backup (e.g. just after one)
#   deploy/update.sh --rebuild     # rebuild and restart even if there is no new version (e.g. after editing deploy/.env)
#
# Stops at the first problem: a failed backup, local changes on the server that would conflict with the new version,
# or a service that does not come up (its last log lines are shown).
set -euo pipefail

main() {                      # everything in a function: bash reads it whole before "git pull" can change this file
  cd "$(dirname "$0")/.."
  local ENV_FILE=${ENV_FILE:-deploy/.env}
  local DC=${PRAYOGA_DC:-"docker compose -f deploy/docker-compose.yml --env-file $ENV_FILE"}
  # Quantum ESPRESSO switched on: the QE worker is rebuilt and restarted with the rest (else it would keep running the
  # old version next to the new api)
  if [ -z "${PRAYOGA_DC:-}" ] && grep -Eq '^[[:space:]]*QE_AVAILABLE[[:space:]]*=[[:space:]]*"?true' "$ENV_FILE" 2>/dev/null; then
    DC="$DC --profile qe"
  fi
  local backup=1 rebuild=0
  for arg in "$@"; do
    case "$arg" in
      --no-backup) backup=0 ;;
      --rebuild) rebuild=1 ;;
      -h|--help) sed -n '2,9p' "$0"; return 0 ;;
      *) echo "unknown option: $arg (see --help)" >&2; return 2 ;;
    esac
  done
  say() { echo "[$(date -u +%FT%TZ)] $*"; }

  if [ "$backup" = 1 ]; then
    say "1/4 backup"
    local rc=0
    deploy/backup.sh || rc=$?
    if [ "$rc" = 3 ]; then
      say "the backup is on the server only (the off-server copy failed, see above) - continuing with the update"
    elif [ "$rc" != 0 ]; then
      say "stopped: the backup failed (nothing was changed). Fix it, or run with --no-backup."
      return "$rc"
    fi
  else
    say "1/4 backup skipped"
  fi

  say "2/4 new version from GitHub"
  local before after
  before=$(git rev-parse HEAD)
  git pull --ff-only
  after=$(git rev-parse HEAD)
  if [ "$before" = "$after" ] && [ "$rebuild" = 0 ]; then
    say "already up to date ($(git log -1 --format='%h %s')) - nothing to rebuild (use --rebuild to force)"
    return 0
  fi
  if [ "$before" != "$after" ]; then
    git log --oneline "$before..$after" | sed 's/^/    /'
  fi

  say "3/4 rebuild and restart what changed (a few minutes)"
  $DC up -d --build --remove-orphans

  say "4/4 waiting for the services"
  local waited=0 state bad
  while :; do
    state=$($DC ps --all --format '{{.Service}} {{.State}} {{.Health}}')
    bad=$(echo "$state" | awk '$2 != "running" || ($3 != "" && $3 != "healthy") {print $1}' | sort -u | tr '\n' ' ')
    if [ -z "$bad" ]; then
      break
    fi
    if [ "$waited" -ge "${UPDATE_WAIT_S:-240}" ]; then
      echo "$state" | sed 's/^/    /'
      for s in $bad; do
        echo "---- last log lines of $s ----"
        $DC logs --tail 30 "$s" || true
      done
      say "NOT all services are up after ${waited}s: $bad- see the log lines above"
      return 1
    fi
    sleep 10
    waited=$((waited + 10))
  done
  echo "$state" | sed 's/^/    /'
  # every container on the image just built (a profile service can keep an old one) and the same PRAYOGA / SKFitter
  # versions everywhere; --fix recreates a container left on an old image and checks again
  if command -v python3 > /dev/null 2>&1; then
    if ! python3 tools/stack_versions.py --compose "$DC" --fix; then
      say "NOT all services run the new version - see the table above"
      return 1
    fi
  else
    say "(python3 not found: run 'python tools/stack_versions.py --compose \"$DC\"' to check the versions)"
  fi
  docker image prune -f > /dev/null 2>&1 || true            # old image layers from earlier builds
  say "update done: $(git log -1 --format='%h %s') - reload the site in the browser with Ctrl+Shift+R"
}

main "$@"
exit $?

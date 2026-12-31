#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
# PRAYOGA restore from a folder made by deploy/backup.sh (copy it back from S3 / Azure first if needed).
# REPLACES the current databases and users' files with the backup's.
#
# Each target is emptied first and then restored, in this order, with every service but postgres and redis stopped
# (a sign-in while a database is half restored would create accounts again): Keycloak's database (dropped and created
# again), PRAYOGA's database (the same), the users' files (the volume emptied, the archive unpacked). So a backup
# restores onto a NEWER schema too - e.g. after an upgrade, back to the version before: "pg_restore --clean" into the
# existing database could not drop tables that newer tables reference, and left a mixed schema (rehearsal of
# 20 Dec 2026). Any error, and any failed check (the migration, the row counts, Keycloak's accounts, the number of
# files on the volume against the archive), stops the restore before the site starts again.
#
#   deploy/restore.sh /var/backups/prayoga/20260924T021500Z          # asks before it starts
#   deploy/restore.sh /var/backups/prayoga/20260924T021500Z --yes    # does not ask
set -euo pipefail
cd "$(dirname "$0")/.."

SRC=${1:?usage: deploy/restore.sh <backup folder> [--yes]}
ENV_FILE=${ENV_FILE:-deploy/.env}
DC=${PRAYOGA_DC:-"docker compose -f deploy/docker-compose.yml --env-file $ENV_FILE"}

# conf NAME DEFAULT: the environment, else deploy/.env, else DEFAULT (as in backup.sh)
conf() {
  local v="${!1:-}"
  if [ -z "$v" ] && [ -f "$ENV_FILE" ]; then
    v=$(grep -E "^$1=" "$ENV_FILE" | tail -n 1 | cut -d= -f2- | sed -e 's/^"//' -e 's/"$//' || true)
  fi
  echo "${v:-$2}"
}
DB=$(conf PRAYOGA_DB_NAME prayog)        # database and its owner: "prayog" on installs from before the rename
DUMP=prayoga.dump
[ -f "$SRC/$DUMP" ] || DUMP=prayog.dump   # COMPAT(prayog): backups made before the rename
for f in "$DUMP" keycloak.dump SHA256SUMS; do
  [ -f "$SRC/$f" ] || { echo "$SRC/$f is missing - not a backup folder?" >&2; exit 1; }
done
(cd "$SRC" && sha256sum --quiet -c SHA256SUMS) || { echo "the backup's checksums do not match" >&2; exit 1; }

if [ "${2:-}" != "--yes" ]; then
  read -r -p "Replace ALL current data (databases and users' files) with the backup $SRC? Type yes: " ok
  [ "$ok" = "yes" ] || { echo "nothing changed"; exit 1; }
fi

say() { echo "[$(date -u +%FT%TZ)] $*"; }
psql_() { $DC exec -T postgres psql -v ON_ERROR_STOP=1 -U "$DB" -d postgres -qtA "$@"; }

say "stopping the site (every service but postgres and redis)"
$DC --profile qe stop
$DC up -d postgres redis
ready=0
for _ in $(seq 1 30); do
  if $DC exec -T postgres pg_isready -U "$DB" > /dev/null 2>&1; then ready=1; break; fi
  sleep 2
done
[ "$ready" = 1 ] || { echo "postgres does not answer - nothing restored" >&2; exit 1; }

# a database dropped and created again (empty), owned by its user, then the dump restored into it
restore_db() {  # restore_db NAME OWNER DUMPFILE
  say "database $1: emptied (dropped and created again), then restored"
  psql_ -c "DROP DATABASE IF EXISTS \"$1\" WITH (FORCE)"
  psql_ -c "CREATE DATABASE \"$1\" OWNER \"$2\""
  $DC exec -T postgres pg_restore -U "$DB" -d "$1" --no-owner --role="$2" --exit-on-error < "$3"
}
restore_db keycloak keycloak "$SRC/keycloak.dump"
restore_db "$DB" "$DB" "$SRC/$DUMP"

# The archive's layout: backup.sh's is "files/..." (tar -C /data files); a copy made from the volume itself is
# "./..." (tar -C <volume> .). Each is unpacked so that its files land in /data/files - a "./..." archive unpacked
# into /data would leave them outside the volume (rehearsal of 20 Dec 2026: 0 files on the volume).
files_layout() {  # prints "files" or "flat"; reads the archive's list of names on stdin
  awk '$0 == "." || $0 == "./" || $0 == "files" || $0 == "files/" { next }
       /^files\// { f++; next } { o++ }
       END { if (f > 0 && o == 0) print "files"; else print "flat" }'
}

fail=0
bad() { echo "  CHECK FAILED: $*" >&2; fail=1; }

if [ -f "$SRC/files.tar.gz" ]; then
  layout=$(tar -tzf "$SRC/files.tar.gz" | files_layout)
  in_backup=$(tar -tzf "$SRC/files.tar.gz" | grep -vc '/$' || true)
  if [ "$layout" = files ]; then into=/data; else into=/data/files; fi
  say "users' files: the volume emptied, then unpacked (archive layout: $layout, into $into)"
  $DC run --rm --no-deps -T api sh -c "set -e; find /data/files -mindepth 1 -delete; tar -C $into -xzf -" \
    < "$SRC/files.tar.gz"
fi

say "checks"
# Each value is printed by the command itself after a "RESULT:" mark and read back from that mark alone: "docker compose
# run" writes its progress ("Container ...-api-run-... Creating / Created") into the captured output (rehearsal of
# 20 Dec 2026: "files on the volume differ" while both were 2816).
pick() { tr -d '\r' | sed -n 's/.*RESULT:\([0-9A-Za-z_/]*\).*/\1/p' | tail -n 1; }
q() { { $DC exec -T postgres psql -U "$DB" -d "$1" -qtA -c "select 'RESULT:' || ($2)" 2>/dev/null || true; } | pick; }
version=$(q "$DB" 'select version_num from alembic_version')
echo "  PRAYOGA's database at: ${version:-?}"
[[ "$version" =~ ^[0-9A-Za-z_]+$ ]] || bad "no alembic version in $DB"
counts=$(q "$DB" "select concat_ws('/', (select count(*) from users), (select count(*) from projects), (select count(*) from files), (select count(*) from jobs))")
echo "  users / projects / files / jobs: ${counts:+${counts//\// / }}"
[[ "$counts" =~ ^[0-9]+/[0-9]+/[0-9]+/[0-9]+$ ]] || bad "the row counts could not be read"
accounts=$(q keycloak 'select count(*) from user_entity')
echo "  Keycloak accounts: ${accounts:-?}"
[[ "$accounts" =~ ^[0-9]+$ ]] && [ "$accounts" -gt 0 ] || bad "no accounts in Keycloak's database"
if [ -f "$SRC/files.tar.gz" ]; then
  on_volume=$({ $DC run --rm --no-deps -T api sh -c 'echo "RESULT:$(find /data/files -type f | wc -l | tr -d " ")"' \
                2>/dev/null || true; } | pick)
  echo "  files on the volume: ${on_volume:-?} (in the backup: $in_backup)"
  if ! [[ "$on_volume" =~ ^[0-9]+$ ]]; then
    bad "the number of files on the volume could not be read"
  elif [ "$on_volume" -ne "$in_backup" ]; then
    bad "files on the volume ($on_volume) differ from the backup ($in_backup)"
  fi
fi
if [ "$fail" != 0 ]; then
  echo "NOT started: a check failed (above). postgres and redis are up, every other service is stopped;" \
       "fix the cause and run the restore again." >&2
  exit 1
fi

say "starting the site"
if [ "$(conf QE_AVAILABLE false)" = true ]; then $DC --profile qe up -d; else $DC up -d; fi
say "restored from $SRC"

#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
# PRAYOGA backup: both databases (PRAYOGA and Keycloak) and the users' files, into BACKUP_DIR/<time>/,
# then (optionally) a copy off the server: S3 (aws cli) or Azure Blob (azcopy).
#
#   deploy/backup.sh                 # from the repository folder on the server; e.g. nightly from cron:
#   15 2 * * *  cd /opt/prayoga && deploy/backup.sh >> /var/backups/prayoga/backup.log 2>&1
#
# The log goes into BACKUP_DIR, which the cron user owns: not /var/log, where a normal user cannot create a file - the
# shell then fails the redirection, backup.sh never starts, and cron says nothing (an edu install, Dec 2026). After
# setting up cron, check the next morning that a new <time> folder is there.
#
# Settings (in deploy/.env or the environment):
#   BACKUP_DIR        where backups are kept on the server       (default /var/backups/prayoga, or
#                     /var/backups/prayog where only that exists: installs from before the PRAYOGA rename)
#   BACKUP_KEEP_DAYS  local backups older than this are removed  (default 14)
#   BACKUP_S3_URI     e.g. s3://my-prayoga-backups/pilot           (needs the aws cli and write access)
#   BACKUP_AZURE_URL  e.g. https://acct.blob.core.windows.net/backups  (needs azcopy: a SAS token in the URL,
#                     or - without one - the VM's managed identity, used automatically)
# Exit status: 0 done; 3 the local backup is made but the off-server copy failed; other: no backup.
# Restore: deploy/restore.sh <backup folder>
set -euo pipefail
cd "$(dirname "$0")/.."

ENV_FILE=${ENV_FILE:-deploy/.env}
DC=${PRAYOGA_DC:-"docker compose -f deploy/docker-compose.yml --env-file $ENV_FILE"}

conf() {  # conf NAME DEFAULT: the environment, else deploy/.env, else DEFAULT
  local v="${!1:-}"
  if [ -z "$v" ] && [ -f "$ENV_FILE" ]; then
    v=$(grep -E "^$1=" "$ENV_FILE" | tail -n 1 | cut -d= -f2- | sed -e 's/^"//' -e 's/"$//' || true)
  fi
  echo "${v:-$2}"
}

DEFAULT_DIR=/var/backups/prayoga
[ -d /var/backups/prayog ] && [ ! -d /var/backups/prayoga ] && DEFAULT_DIR=/var/backups/prayog   # COMPAT(prayog)
BACKUP_DIR=$(conf BACKUP_DIR "$DEFAULT_DIR")
DB=$(conf PRAYOGA_DB_NAME prayog)        # database and its owner: "prayog" on installs from before the rename
KEEP=$(conf BACKUP_KEEP_DAYS 14)
S3_URI=$(conf BACKUP_S3_URI "")
AZ_URL=$(conf BACKUP_AZURE_URL "")
STORAGE=$(conf PRAYOGA_STORAGE_BACKEND local)

# postgres and api must be running (a backup cannot be made from a stopped or restarting container)
for svc in postgres api; do
  if ! $DC ps --status running --services 2>/dev/null | grep -qx "$svc"; then
    echo "backup not made: the $svc service is not running - see: docker compose -f deploy/docker-compose.yml ps" >&2
    exit 1
  fi
done

STAMP=$(date -u +%Y%m%dT%H%M%SZ)
OUT="$BACKUP_DIR/$STAMP"
umask 077
mkdir -p "$OUT"
trap 'rc=$?; if [ $rc -ne 0 ]; then rm -rf "$OUT"; echo "backup FAILED (exit $rc) - the partial folder was removed" >&2; fi' EXIT
echo "[$(date -u +%FT%TZ)] backup to $OUT"

$DC exec -T postgres pg_dump -U "$DB" -Fc "$DB" > "$OUT/prayoga.dump"
$DC exec -T postgres pg_dump -U "$DB" -Fc keycloak > "$OUT/keycloak.dump"
if [ "$STORAGE" = "local" ]; then
  $DC exec -T api tar -C /data -czf - files > "$OUT/files.tar.gz"
else
  echo "files are in S3 ($STORAGE): not copied here - keep versioning on for the bucket"
  # the admin's SKFitter parameter sets stay on the server's disk
  $DC exec -T api sh -c 'test -d /data/files/param-sets && tar -C /data -czf - files/param-sets || true' \
    > "$OUT/files.tar.gz"
  [ -s "$OUT/files.tar.gz" ] || rm -f "$OUT/files.tar.gz"
fi
(cd "$OUT" && sha256sum -- * > SHA256SUMS)
du -sh "$OUT" | cut -f1 | sed 's/^/size: /'

# The local backup is complete from here on: a failing off-server copy keeps it and says why (exit 3).
trap - EXIT
offsite_failed=0
copy_failed() {   # copy_failed WHAT LOG HINT
  offsite_failed=1
  echo "WARNING: the copy to $1 FAILED - the local backup $OUT is kept. Last lines of the output:" >&2
  tail -n 12 "$2" | sed 's/^/    /' >&2
  echo "  $3" >&2
}
if [ -n "$S3_URI" ]; then
  log=$(mktemp)
  if ! command -v aws >/dev/null; then
    echo "aws: command not found" > "$log"
    copy_failed "S3" "$log" "install the AWS CLI on the server (docs/PILOT_GUIDE.md)."
  elif aws s3 cp --recursive --only-show-errors "$OUT" "${S3_URI%/}/$STAMP/" > "$log" 2>&1; then
    echo "copied to ${S3_URI%/}/$STAMP/"
  else
    copy_failed "S3 (${S3_URI})" "$log" "check the server's role / keys can write to the bucket."
  fi
  rm -f "$log"
fi
if [ -n "$AZ_URL" ]; then
  case "$AZ_URL" in *\?*) ;; *) export AZCOPY_AUTO_LOGIN_TYPE="${AZCOPY_AUTO_LOGIN_TYPE:-MSI}" ;; esac   # no SAS: managed identity
  log=$(mktemp)
  if ! command -v azcopy >/dev/null; then
    echo "azcopy: command not found" > "$log"
    copy_failed "Azure Blob" "$log" "install AzCopy (docs/PILOT_GUIDE_AZURE.md, step 5)."
  elif azcopy copy "$OUT" "$AZ_URL" --recursive --log-level ERROR > "$log" 2>&1; then
    echo "copied to Azure Blob (${AZ_URL%%\?*}/$STAMP)"
  else
    copy_failed "Azure Blob (${AZ_URL%%\?*})" "$log" \
      "usual causes: the VM's managed identity lacks the role 'Storage Blob Data Contributor' on the storage account or container (assignments take ~5-10 min to apply), the identity is not switched on for the VM, or BACKUP_AZURE_URL is not https://<account>.blob.core.windows.net/<container> - see docs/PILOT_GUIDE_AZURE.md, troubleshooting."
  fi
  rm -f "$log"
fi

find "$BACKUP_DIR" -mindepth 1 -maxdepth 1 -type d -name '20*Z' -mtime +"$KEEP" -exec rm -rf {} +
if [ "$offsite_failed" = 1 ]; then
  echo "[$(date -u +%FT%TZ)] backup done on the server only (the off-server copy failed, see above)"
  exit 3
fi
echo "[$(date -u +%FT%TZ)] backup done"

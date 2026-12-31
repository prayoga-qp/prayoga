#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
# Add "Organization(s) affiliated with", "Country" (drop-down) and the tick boxes "I'm joining PRAYOGA as a student in a
# course" and "I want to teach with PRAYOGA" to the
# registration form of the RUNNING Keycloak, and put them into the login token (claims "organization", "country",
# "student", "teach") for the PRAYOGA server.
# (A new installation gets them from deploy/keycloak/prayoga-realm.json (prayog-realm.json before the rename); Keycloak reads that file only once, when
# it creates the realm - so an existing server needs this script.) Safe to run again; it replaces the fields.
#
#   deploy/keycloak-profile.sh          # on the server, from the repository folder (the stack must be running)
#
# Uses Keycloak's admin tool inside the keycloak container with the admin account of deploy/.env
# (KEYCLOAK_ADMIN_USER / KEYCLOAK_ADMIN_PASSWORD), and python3 on the server. The fields themselves are defined
# in deploy/keycloak/user_profile.py (country list: deploy/keycloak/countries.tsv).
set -euo pipefail
cd "$(dirname "$0")/.."

ENV_FILE=${ENV_FILE:-deploy/.env}
DC=${PRAYOGA_DC:-"docker compose -f deploy/docker-compose.yml --env-file $ENV_FILE"}
REALM=${REALM:-${PRAYOGA_KEYCLOAK_REALM:-prayog}}   # "prayog": installs from before the PRAYOGA rename
CFG=${KCADM_CONFIG:-/tmp/kcadm-prayoga.config}

conf() {  # conf NAME DEFAULT: the environment, else deploy/.env, else DEFAULT
  local v="${!1:-}"
  if [ -z "$v" ] && [ -f "$ENV_FILE" ]; then
    v=$(grep -E "^$1=" "$ENV_FILE" | tail -n 1 | cut -d= -f2- | sed -e 's/^"//' -e 's/"$//' || true)
  fi
  echo "${v:-$2}"
}

command -v python3 >/dev/null || { echo "python3 is needed (sudo apt install python3)" >&2; exit 1; }
if [ -n "${KCADM:-}" ]; then                 # testing: an already logged-in kcadm.sh on this machine
  kc() { $KCADM "$@" --config "$CFG"; }
else
  ADMIN_USER=$(conf KEYCLOAK_ADMIN_USER "")
  ADMIN_PASSWORD=$(conf KEYCLOAK_ADMIN_PASSWORD "")
  [ -n "$ADMIN_USER" ] && [ -n "$ADMIN_PASSWORD" ] || {
    echo "KEYCLOAK_ADMIN_USER / KEYCLOAK_ADMIN_PASSWORD are not set (deploy/.env or the environment)" >&2; exit 1; }
  echo "Logging in to Keycloak as $ADMIN_USER ..."
  $DC exec -T -e "KCU=$ADMIN_USER" -e "KCP=$ADMIN_PASSWORD" keycloak sh -c \
    "/opt/keycloak/bin/kcadm.sh config credentials --config $CFG --server http://localhost:8080/auth \
     --realm master --user \"\$KCU\" --password \"\$KCP\"" >/dev/null || {
    echo "Login failed. If the Keycloak admin password was changed in the admin console, run with" >&2
    echo "  KEYCLOAK_ADMIN_USER=... KEYCLOAK_ADMIN_PASSWORD=... deploy/keycloak-profile.sh" >&2; exit 1; }
  kc() { $DC exec -T keycloak /opt/keycloak/bin/kcadm.sh "$@" --config "$CFG"; }
fi

TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

echo "Registration form: adding 'Organization(s) affiliated with' and 'Country' ..."
kc get users/profile -r "$REALM" > "$TMP/profile.json"
python3 deploy/keycloak/user_profile.py merge < "$TMP/profile.json" > "$TMP/new.json"
kc update users/profile -r "$REALM" -f - < "$TMP/new.json"

echo "Login token: adding the claims 'organization' and 'country' ..."
CID=$(kc get clients -r "$REALM" -q clientId="$REALM-web" --fields id --format csv --noquotes | tr -d '\r')
[ -n "$CID" ] || { echo "client $REALM-web not found in realm $REALM" >&2; exit 1; }
HAVE=$(kc get "clients/$CID/protocol-mappers/models" -r "$REALM" --fields name --format csv --noquotes | tr -d '\r')
python3 deploy/keycloak/user_profile.py mappers > "$TMP/mappers.jsonl"
while IFS= read -r m; do
  name=$(printf '%s' "$m" | python3 -c 'import json, sys; print(json.load(sys.stdin)["name"])')
  if printf '%s\n' "$HAVE" | grep -qxF "$name"; then
    echo "  $name: already there"
  else
    printf '%s' "$m" | kc create "clients/$CID/protocol-mappers/models" -r "$REALM" -f -
    echo "  $name: added"
  fi
done < "$TMP/mappers.jsonl"

echo "Done. New users fill in both fields when they register; existing users are asked once at their next login."
echo "The PRAYOGA user list (Admin -> Users) shows them after each user's next login."

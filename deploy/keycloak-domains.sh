#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
# Let logins work from every name the site is served under: sets the web client's addresses in the RUNNING Keycloak
# (root URL = PRAYOGA_DOMAIN; valid redirect URIs, post-logout redirect URIs and web origins = PRAYOGA_DOMAIN and each
# of PRAYOGA_ALSO_DOMAINS). Keycloak's own address (KC_HOSTNAME) stays PRAYOGA_DOMAIN. A new install gets the main
# name from deploy/keycloak/prayoga-realm.json; run this after changing PRAYOGA_DOMAIN or PRAYOGA_ALSO_DOMAINS in
# deploy/.env (and "deploy/update.sh --rebuild"). Safe to run again; it replaces the lists.
#
#   deploy/keycloak-domains.sh          # on the server, from the repository folder (the stack must be running)
#
# Uses Keycloak's admin tool inside the keycloak container with the admin account of deploy/.env
# (KEYCLOAK_ADMIN_USER / KEYCLOAK_ADMIN_PASSWORD), and python3 on the server.
set -euo pipefail
cd "$(dirname "$0")/.."

ENV_FILE=${ENV_FILE:-deploy/.env}
DC=${PRAYOGA_DC:-"docker compose -f deploy/docker-compose.yml --env-file $ENV_FILE"}
CFG=${KCADM_CONFIG:-/tmp/kcadm-prayoga.config}

conf() {  # conf NAME DEFAULT: the environment, else deploy/.env, else DEFAULT
  local v="${!1:-}"
  if [ -z "$v" ] && [ -f "$ENV_FILE" ]; then
    v=$(grep -E "^$1=" "$ENV_FILE" | tail -n 1 | cut -d= -f2- | sed -e 's/^"//' -e 's/"$//' || true)
  fi
  echo "${v:-$2}"
}

REALM=${REALM:-$(conf PRAYOGA_KEYCLOAK_REALM prayog)}   # "prayog": installs from before the PRAYOGA rename
MAIN=$(conf PRAYOGA_DOMAIN "$(conf PRAYOG_DOMAIN "")")   # COMPAT(prayog): an older deploy/.env names it PRAYOG_DOMAIN
ALSO=$(conf PRAYOGA_ALSO_DOMAINS "")
[ -n "$MAIN" ] || { echo "PRAYOGA_DOMAIN is not set (deploy/.env)" >&2; exit 1; }
command -v python3 >/dev/null || { echo "python3 is needed (sudo apt install python3)" >&2; exit 1; }

if [ -n "${KCADM:-}" ]; then                 # testing: an already logged-in kcadm.sh on this machine
  kc() { $KCADM "$@" --config "$CFG"; }
else
  ADMIN_USER=$(conf KEYCLOAK_ADMIN_USER "")
  ADMIN_PASSWORD=$(conf KEYCLOAK_ADMIN_PASSWORD "")
  [ -n "$ADMIN_USER" ] && [ -n "$ADMIN_PASSWORD" ] || {
    echo "KEYCLOAK_ADMIN_USER / KEYCLOAK_ADMIN_PASSWORD are not set (deploy/.env or the environment)" >&2; exit 1; }
  $DC exec -T -e "KCU=$ADMIN_USER" -e "KCP=$ADMIN_PASSWORD" keycloak sh -c \
    "/opt/keycloak/bin/kcadm.sh config credentials --config $CFG --server http://localhost:8080/auth \
     --realm master --user \"\$KCU\" --password \"\$KCP\"" >/dev/null || {
    echo "Keycloak login failed: run with KEYCLOAK_ADMIN_USER=... KEYCLOAK_ADMIN_PASSWORD=... $0" >&2; exit 1; }
  kc() { $DC exec -T keycloak /opt/keycloak/bin/kcadm.sh "$@" --config "$CFG"; }
fi

CID=$(kc get clients -r "$REALM" -q clientId="$REALM-web" --fields id --format csv --noquotes | tr -d '\r')
[ -n "$CID" ] || { echo "client $REALM-web not found in realm $REALM" >&2; exit 1; }
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
kc get "clients/$CID" -r "$REALM" > "$TMP/client.json"
MAIN="$MAIN" ALSO="$ALSO" python3 deploy/keycloak/client_domains.py < "$TMP/client.json" > "$TMP/new.json"
kc update "clients/$CID" -r "$REALM" -f - < "$TMP/new.json"
echo "Client $REALM-web (realm $REALM): addresses $MAIN ${ALSO:+$ALSO }- logins from these names return there."

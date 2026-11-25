#!/usr/bin/env bash
# Adds secrets the server creates itself. Existing values are never changed. Used by setup.sh and update.sh.
set -euo pipefail

ENV_FILE="${1:-/etc/esvex/esvex.env}"

if ! grep -q '^AUTH_JWT_SECRET=.' "$ENV_FILE"; then
  secret="$(openssl rand -hex 32)"
  sed -i '/^AUTH_JWT_SECRET=$/d' "$ENV_FILE"
  # A file without a final line break would join two settings.
  [ -z "$(tail -c1 "$ENV_FILE")" ] || echo >>"$ENV_FILE"
  echo "AUTH_JWT_SECRET=$secret" >>"$ENV_FILE"
  echo "created AUTH_JWT_SECRET"
fi

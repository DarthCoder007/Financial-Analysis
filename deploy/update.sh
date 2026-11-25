#!/usr/bin/env bash
# Deploys the newest main:  sudo bash /opt/esvex/deploy/update.sh
# main() is read completely before it runs, because git replaces this file.
set -euo pipefail

main() {
  [ "$(id -u)" -eq 0 ] || { echo "run as root" >&2; exit 1; }
  cd /opt/esvex
  local before
  before="$(git rev-parse --short HEAD)"
  systemctl start esvex-backup.service
  git pull -q --ff-only
  (cd backend && env UV_PYTHON=/usr/bin/python3.12 UV_PYTHON_DOWNLOADS=never \
    uv sync --frozen --no-dev --compile-bytecode)
  bash deploy/ensure-secrets.sh
  install -m 644 deploy/esvex.service deploy/esvex-backup.service deploy/esvex-backup.timer \
    /etc/systemd/system/
  systemctl daemon-reload
  systemctl restart esvex
  bash deploy/wait-healthy.sh
  echo "updated: $before -> $(git rev-parse --short HEAD)"
  exit
}

main "$@"

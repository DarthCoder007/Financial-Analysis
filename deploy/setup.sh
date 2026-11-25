#!/usr/bin/env bash
# Installs Esvex on a clean Ubuntu 24.04 server. Safe to run again.
#   sudo bash setup.sh api.example.com
set -euo pipefail

DOMAIN="${1:-}"
REPO="git@github.com:DarthCoder007/Financial-Analysis.git"
UV_VERSION="0.13.9"
APP=/opt/esvex
KEY=/root/.ssh/esvex_deploy
KNOWN=/root/.ssh/esvex_known_hosts

[ "$(id -u)" -eq 0 ] || { echo "run as root" >&2; exit 1; }
[[ "$DOMAIN" =~ ^[a-z0-9-]+(\.[a-z0-9-]+)+$ ]] || { echo "usage: setup.sh <domain>" >&2; exit 1; }
. /etc/os-release
[ "${VERSION_ID:-}" = "24.04" ] || { echo "Ubuntu 24.04 expected, found ${PRETTY_NAME:-?}" >&2; exit 1; }

echo "== packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -yq ca-certificates curl git gnupg openssh-client python3.12 python3.12-venv \
  sqlite3 tzdata ufw unattended-upgrades
if ! command -v caddy >/dev/null; then
  curl -fsSL https://dl.cloudsmith.io/public/caddy/stable/gpg.key |
    gpg --dearmor --yes -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -fsSL https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt \
    -o /etc/apt/sources.list.d/caddy-stable.list
  chmod 644 /usr/share/keyrings/caddy-stable-archive-keyring.gpg \
    /etc/apt/sources.list.d/caddy-stable.list
  apt-get update -q
  apt-get install -yq caddy
fi
if [ "$(uv --version 2>/dev/null | cut -d' ' -f2)" != "$UV_VERSION" ]; then
  curl -fsSL "https://astral.sh/uv/$UV_VERSION/install.sh" |
    env UV_INSTALL_DIR=/usr/local/bin UV_NO_MODIFY_PATH=1 sh
fi

echo "== firewall"
# Every port sshd uses stays open (providers often move it away from 22).
mkdir -p /run/sshd
ssh_ports="$(sshd -T | sed -n 's/^port //p') $(cut -d' ' -f4 <<<"${SSH_CONNECTION:-}")"
# Without this check a failing sshd -T would lock the administrator out.
[[ "$ssh_ports" =~ [0-9] ]] || { echo "SSH port not found; firewall left unchanged" >&2; exit 1; }
for port in $ssh_ports; do
  ufw allow "$port/tcp" >/dev/null
done
ufw allow 80/tcp >/dev/null
ufw allow 443/tcp >/dev/null
ufw allow 443/udp >/dev/null
ufw --force enable

echo "== code"
install -d -m 700 /root/.ssh
[ -f "$KEY" ] || ssh-keygen -q -t ed25519 -N "" -C esvex-deploy -f "$KEY"
# GitHub's published host key.
echo "github.com ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl" >"$KNOWN"
export GIT_SSH_COMMAND="ssh -i $KEY -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile=$KNOWN"
if [ ! -d "$APP/.git" ]; then
  if ! git ls-remote "$REPO" HEAD >/dev/null; then
    echo
    echo "GitHub does not accept this server yet. Add this key as a READ-ONLY deploy key"
    echo "(repository > Settings > Deploy keys), then run setup.sh again:"
    echo
    cat "$KEY.pub"
    exit 2
  fi
  git clone -q --branch main "$REPO" "$APP"
  git -C "$APP" config core.sshCommand "$GIT_SSH_COMMAND"
fi

echo "== application"
id esvex >/dev/null 2>&1 || useradd --system --home-dir /var/lib/esvex --shell /usr/sbin/nologin esvex
install -d -o esvex -g esvex -m 700 /var/lib/esvex
install -d -m 700 /etc/esvex
[ -f /etc/esvex/esvex.env ] || install -m 600 "$APP/deploy/esvex.env.example" /etc/esvex/esvex.env
bash "$APP/deploy/ensure-secrets.sh"
(cd "$APP/backend" && env UV_PYTHON=/usr/bin/python3.12 UV_PYTHON_DOWNLOADS=never \
  uv sync --frozen --no-dev --compile-bytecode)

echo "== services"
install -m 644 "$APP/deploy/esvex.service" "$APP/deploy/esvex-backup.service" \
  "$APP/deploy/esvex-backup.timer" /etc/systemd/system/
sed "s/__DOMAIN__/$DOMAIN/" "$APP/deploy/Caddyfile" >/etc/caddy/Caddyfile
caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
systemctl daemon-reload
systemctl enable -q esvex esvex-backup.timer caddy
systemctl restart esvex
systemctl start esvex-backup.timer
systemctl reload-or-restart caddy
bash "$APP/deploy/wait-healthy.sh"

grep -q '^ANTHROPIC_API_KEY=.' /etc/esvex/esvex.env ||
  echo "NOTE: ANTHROPIC_API_KEY is empty; edit /etc/esvex/esvex.env, then: systemctl restart esvex"
echo "done: https://$DOMAIN/api/v1/health"

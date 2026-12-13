#!/usr/bin/env bash
# Put the dashboard (with the trading desk office as its front page) on your own domain through a Cloudflare
# Tunnel. Run as root on the server, after setup_server.sh:
#   bash /opt/tiim/deploy/setup_domain.sh
# See DOMAIN.md for the Cloudflare side (create the tunnel, copy its token, add the hostname).
# Safe to run again. The tunnel connects out to Cloudflare, so no port has to be open on the server.
set -euo pipefail

APP=/opt/tiim
ENV="$APP/.env"
[ "$(id -u)" = 0 ] || { echo "Run as root."; exit 1; }
[ -f "$ENV" ] || { echo "No $ENV: run setup_server.sh first."; exit 1; }

set_env() {   # set_env KEY VALUE: replace or add a line in .env
  python3 - "$ENV" "$1" "$2" <<'PY'
import re, sys
path, key, value = sys.argv[1:4]
s = open(path).read()
line = f"{key}={value}"
s = re.sub(rf"^{key}=.*$", lambda m: line, s, flags=re.M) if re.search(rf"^{key}=", s, flags=re.M) else s.rstrip("\n") + "\n" + line + "\n"
open(path, "w").write(s)
PY
}

# The dashboard will be on the public internet: it must have a password.
if ! grep -qE '^DASHBOARD_PASSWORD=.+' "$ENV"; then
  read -r -s -p "The dashboard has no password. Choose one (it will be on the internet): " DASH_PW </dev/tty; echo
  [ "${#DASH_PW}" -ge 10 ] || { echo "Use at least 10 characters."; exit 1; }
  set_env DASHBOARD_PASSWORD "$DASH_PW"
fi

echo "==> Installing cloudflared (Cloudflare's tunnel client)"
if ! command -v cloudflared >/dev/null; then
  mkdir -p --mode=0755 /usr/share/keyrings
  curl -fsSL https://pkg.cloudflare.com/cloudflare-main.gpg -o /usr/share/keyrings/cloudflare-main.gpg
  echo "deb [signed-by=/usr/share/keyrings/cloudflare-main.gpg] https://pkg.cloudflare.com/cloudflared any main" \
    > /etc/apt/sources.list.d/cloudflared.list
  apt-get update -qq && apt-get install -y -qq cloudflared >/dev/null
fi

if systemctl is-active --quiet cloudflared; then
  echo "    the tunnel service is already running (to change the token: cloudflared service uninstall, then run this again)"
else
  echo
  echo "Paste the tunnel token from Cloudflare (Zero Trust > Networks > Tunnels > your tunnel)."
  echo "It's the long text after 'cloudflared service install'. It won't show on screen."
  read -r -s -p "Tunnel token: " TOKEN </dev/tty; echo
  TOKEN="${TOKEN##* }"        # accept the whole copied command too
  [ "${#TOKEN}" -ge 50 ] || { echo "That doesn't look like a tunnel token."; exit 1; }
  cloudflared service install "$TOKEN" >/dev/null
  unset TOKEN
fi

echo "==> The trading desk office becomes the front page; the full dashboard moves to /dashboard"
set_env DASHBOARD_HOME office
chown tiim:tiim "$ENV"; chmod 600 "$ENV"

echo "==> The dashboard now listens only inside the server (the tunnel reaches it there)"
mkdir -p /etc/systemd/system/tiim-dashboard.service.d
cat > /etc/systemd/system/tiim-dashboard.service.d/domain.conf <<'UNIT'
[Service]
ExecStart=
ExecStart=/opt/tiim/.venv/bin/python -m tiim dashboard --host 127.0.0.1 --port 8000
UNIT
systemctl daemon-reload
systemctl restart tiim-dashboard
ufw delete allow 8000/tcp >/dev/null 2>&1 || true

sleep 3
code=$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8000/ || true)
if [ "$code" = 200 ] || [ "$code" = 401 ]; then
  echo "    dashboard is up on the server"
else
  echo "    the dashboard didn't answer yet: check with journalctl -u tiim-dashboard -n 50"
fi
echo
echo "Done. In Cloudflare, give the tunnel a public hostname (see DOMAIN.md):"
echo "  hostname: meetgrandnash.com (or a subdomain such as desk.meetgrandnash.com)"
echo "  service:  HTTP  ->  localhost:8000"
echo "Then open https://YOUR-HOSTNAME and log in with any name + your dashboard password."
echo "To go back to http://SERVER_IP:8000: rm /etc/systemd/system/tiim-dashboard.service.d/domain.conf,"
echo "  systemctl daemon-reload && systemctl restart tiim-dashboard && ufw allow 8000/tcp"

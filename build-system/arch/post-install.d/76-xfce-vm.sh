#!/bin/bash
# XFCE desktop configuration for VM use: lightdm auto-login, disable screen
# blanking, and keep the display output active over VNC.
set -euo pipefail

if [[ "${REGICIDE_DESKTOP:-cosmic}" != "xfce" ]]; then
    exit 0
fi

# 1. LightDM auto-login regicide directly into XFCE; do not show the greeter.
mkdir -p /etc/lightdm/lightdm.conf.d
cat > /etc/lightdm/lightdm.conf.d/50-regicide-autologin.conf <<'EOF'
[Seat:*]
autologin-user=regicide
autologin-user-timeout=0
EOF

# Ensure lightdm is the display manager and no getty fights for tty1.
rm -f /etc/systemd/system/getty.target.wants/getty@tty1.service
systemctl enable lightdm || true

# 2. Disable XFCE screen blanking / suspend-on-idle for the live session.
mkdir -p /home/regicide/.config/xfce4/xfconf/xfce-perchannel-xml
cat > /home/regicide/.config/xfce4/xfconf/xfce-perchannel-xml/xfce4-screensaver.xml <<'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<channel name="xfce4-screensaver" version="1.0">
  <property name="savage-battery" type="bool" value="false"/>
  <property name="lock-enabled" type="bool" value="false"/>
  <property name="saver-enabled" type="bool" value="false"/>
</channel>
EOF
chown -R regicide:regicide /home/regicide/.config

# 3. User-level idle inhibitor fallback in case the config isn't honored.
mkdir -p /etc/systemd/user
cat > /etc/systemd/user/keep-xfce-awake.service <<'EOF'
[Unit]
Description=Keep XFCE display awake
After=graphical-session.target

[Service]
Type=simple
ExecStart=/usr/local/bin/keep-xfce-awake
Restart=on-failure
RestartSec=10

[Install]
WantedBy=default.target
EOF

cat > /usr/local/bin/keep-xfce-awake <<'EOF'
#!/bin/bash
set -e
# Inhibit sleep/shutdown too — the power manager's explicit suspension bypasses the idle hint.
systemd-inhibit --what=idle:sleep:shutdown:handle-power-key:handle-suspend-key --who="keep-xfce-awake" --why="Keep VM display visible" sleep infinity &
INHIBIT_PID=$!
cleanup() { kill "$INHIBIT_PID" 2>/dev/null || true; }
trap cleanup EXIT
while true; do sleep 30; done
EOF
chmod +x /usr/local/bin/keep-xfce-awake

mkdir -p /home/regicide/.config/systemd/user/default.target.wants
ln -sf /etc/systemd/user/keep-xfce-awake.service \
    /home/regicide/.config/systemd/user/default.target.wants/keep-xfce-awake.service
chown -R regicide:regicide /home/regicide/.config/systemd
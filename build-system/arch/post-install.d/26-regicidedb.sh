#!/bin/bash
# Install the regicideDB binaries into the rootfs (product, optional).
# Default: installed. Set REGICIDE_INCLUDE_REGICIDEDB=0 to exclude.
# Only prebuilt amd64 binaries are available; other arches skip loudly.
set -euo pipefail

INCLUDE="${REGICIDE_INCLUDE_REGICIDEDB:-1}"
BIN_DIR="${REGICIDEDB_BIN_DIR:-}"
ARCH="$(uname -m)"

if [[ "${INCLUDE}" != "1" ]]; then
    echo "26-regicidedb: regicideDB excluded (REGICIDE_INCLUDE_REGICIDEDB=${INCLUDE})"
    exit 0
fi

if [[ "${ARCH}" != "x86_64" && "${ARCH}" != "amd64" ]]; then
    echo "26-regicidedb: skipped — no prebuilt ${ARCH} binary; set REGICIDEDB_BIN_DIR to an arch-matched build dir" >&2
    exit 0
fi

if [[ -z "${BIN_DIR}" || ! -x "${BIN_DIR}/regidicedb" || ! -x "${BIN_DIR}/regidicedb-server" ]]; then
    echo "26-regicidedb: binaries missing (REGICIDEDB_BIN_DIR='${BIN_DIR}') — skipping install" >&2
    exit 0
fi

# Copy into the rootfs. This script runs with / as the rootfs.
install -Dm755 "${BIN_DIR}/regidicedb" "/usr/local/bin/regidicedb"
install -Dm755 "${BIN_DIR}/regidicedb-server" "/usr/local/bin/regidicedb-server"

# Systemd unit (operator enables and provides REGICIDEDB_ADMIN_TOKEN via a
# drop-in; never ship credentials in the image).
cat > /etc/systemd/system/regidicedb.service <<'UNIT'
[Unit]
Description=RegicideDB hosted database service (local install)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
Environment=REGICIDEDB_ROOT=/var/lib/regidicedb
Environment=REGICIDEDB_ADDR=127.0.0.1:8080
# REGICIDEDB_ADMIN_TOKEN must be provided by the operator via a systemd
# drop-in (systemctl edit regidicedb). Never set it in the image.
ExecStart=/usr/local/bin/regidicedb-server
Restart=on-failure
RestartSec=5
RestartPreventExitStatus=2
User=regicide
Group=regicide
NoNewPrivileges=true
ProtectSystem=strict
ReadWritePaths=/var/lib/regidicedb
ProtectHome=true

[Install]
WantedBy=multi-user.target
UNIT

install -d -m0755 /var/lib/regidicedb
# Fix the owner if the regicide user is already present.
chown -R regicide:regicide /var/lib/regidicedb 2>/dev/null || true

echo "26-regicidedb: installed regidicedb binaries into /usr/local/bin"

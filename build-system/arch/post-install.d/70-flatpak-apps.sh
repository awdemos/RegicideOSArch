#!/bin/bash
# Flatpak remote and app installs.
set -euo pipefail

rm -f /boot/*.old

if ! command -v flatpak >/dev/null 2>&1; then
    echo "WARNING: flatpak not installed; skipping Flatpak apps"
    exit 0
fi

flatpak remote-add --system flathub https://flathub.org/repo/flathub.flatpakrepo || true
# COSMIC applets such as Minimon are published in the cosmic Flatpak repo.
flatpak remote-add --system --if-not-exists cosmic https://apt.pop-os.org/cosmic/cosmic.flatpakrepo || true

# The rest are heavy and are installed on first boot unless deferral is disabled.
ESSENTIAL_FLATPAKS=(
    io.github.ungoogled_software.ungoogled_chromium
)
DEFERRED_FLATPAKS=(
    com.protonvpn.www
    io.github.dvlv.boxbuddyrs
    org.gnome.SoundRecorder
    org.virt_manager.virt-manager
)

mkdir -p /var/log/regicide
FLATPAK_LOG="/var/log/regicide/flatpak-essential.log"
: > "${FLATPAK_LOG}"
for app in "${ESSENTIAL_FLATPAKS[@]}"; do
    echo "Installing essential Flatpak: ${app}" | tee -a "${FLATPAK_LOG}"
    if ! flatpak install --system --noninteractive --assumeyes flathub "${app}" >>"${FLATPAK_LOG}" 2>&1; then
        echo "ERROR: essential Flatpak install failed: ${app}" | tee -a "${FLATPAK_LOG}"
        exit 1
    fi
done

# Desktop-search alias for the browser. The flatpak's own export is named
# "Ungoogled Chromium"; this entry makes a plain "chromium" query in the
# COSMIC app search resolve to the same app. Firefox is deliberately not
# shipped; ungoogled-chromium is the only bundled browser.
mkdir -p /usr/share/applications
cat > /usr/share/applications/regicide-chromium.desktop <<'CHROMIUMEOF'
[Desktop Entry]
Type=Application
Name=Chromium
GenericName=Web Browser
Comment=Browse the web (Ungoogled Chromium)
Exec=flatpak run io.github.ungoogled_software.ungoogled_chromium %U
Icon=io.github.ungoogled_software.ungoogled_chromium
Keywords=chromium;browser;web;internet;
Categories=Network;WebBrowser;
Terminal=false
CHROMIUMEOF
chmod 0644 /usr/share/applications/regicide-chromium.desktop

# Minimon COSMIC applet is distributed from the cosmic Flatpak repo, not Flathub.
if [[ "${REGICIDE_DESKTOP:-cosmic}" == "cosmic" ]]; then
    echo "Installing essential Flatpak: io.github.cosmic_utils.minimon-applet (from cosmic repo)" | tee -a "${FLATPAK_LOG}"
    if ! flatpak install --system --noninteractive --assumeyes cosmic io.github.cosmic_utils.minimon-applet >>"${FLATPAK_LOG}" 2>&1; then
        echo "ERROR: essential Flatpak install failed: io.github.cosmic_utils.minimon-applet" | tee -a "${FLATPAK_LOG}"
        exit 1
    fi
fi

if [[ "${REGICIDE_DEFER_FLATPAKS:-1}" == "1" ]]; then
    echo "Deferring heavy Flatpak apps to first-boot service"
    mkdir -p /usr/lib/regicide /var/lib/regicide
    cat > /usr/lib/regicide/install-deferred-flatpaks.sh <<EOF_DEFER
#!/bin/bash
set -euo pipefail
flatpak remote-add --system flathub https://flathub.org/repo/flathub.flatpakrepo || true
if [[ "${REGICIDE_DESKTOP:-cosmic}" == "cosmic" ]]; then
    # COSMIC applets such as Minimon are published in the cosmic Flatpak repo.
    flatpak remote-add --system --if-not-exists cosmic https://apt.pop-os.org/cosmic/cosmic.flatpakrepo || true
fi
for app in \
    com.protonvpn.www \
    io.github.dvlv.boxbuddyrs \
    org.gnome.SoundRecorder \
    org.virt_manager.virt-manager; do
    flatpak install --system --noninteractive --assumeyes flathub "\$app" || true
done
EOF_DEFER
    chmod +x /usr/lib/regicide/install-deferred-flatpaks.sh

    cat > /etc/systemd/system/regicide-deferred-flatpaks.service <<'EOF_SERVICE'
[Unit]
Description=Install deferred Flatpak applications on first boot
After=network-online.target
Wants=network-online.target
ConditionPathExists=!/var/lib/regicide/deferred-flatpaks.done

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/lib/regicide/install-deferred-flatpaks.sh
ExecStartPost=/usr/bin/touch /var/lib/regicide/deferred-flatpaks.done

[Install]
WantedBy=multi-user.target
EOF_SERVICE
    systemctl enable regicide-deferred-flatpaks.service || true
else
    for app in "${DEFERRED_FLATPAKS[@]}"; do
        flatpak install --system --noninteractive --assumeyes flathub "$app" || true
    done
fi

update-desktop-database /usr/share/applications || true
update-desktop-database /var/lib/flatpak/exports/share/applications || true

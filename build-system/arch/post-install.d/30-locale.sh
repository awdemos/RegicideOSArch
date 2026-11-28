#!/bin/bash
# Locale configuration.
set -euo pipefail

cat > /etc/locale.gen << 'EOF'
en_US.UTF-8 UTF-8
EOF
locale-gen

# Explicit UTC timezone symlink (review R175: without it the UTC zone
# only comes from timedated's silent fallback when /etc/localtime is
# absent).
ln -sf /usr/share/zoneinfo/UTC /etc/localtime

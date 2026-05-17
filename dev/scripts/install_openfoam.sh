#!/usr/bin/env bash
# install_openfoam.sh — installs OpenFOAM 12 globally on Ubuntu 22.04 or 24.04 (x86_64)
# Safe to re-run. Skips steps already done.
# Usage: chmod +x scripts/install_openfoam.sh && ./scripts/install_openfoam.sh

set -euo pipefail

OF_VERSION=12
OF_SOURCE="/opt/openfoam${OF_VERSION}/etc/bashrc"

echo "==> Checking system..."

# Architecture check
ARCH=$(uname -m)
if [[ "$ARCH" != "x86_64" ]]; then
  echo "ERROR: OpenFOAM ${OF_VERSION} apt packages are x86_64 only. Got: ${ARCH}"
  echo "       For ARM, use the Docker image instead."
  exit 1
fi

# OS check
source /etc/os-release
echo "    OS:   ${PRETTY_NAME}"
echo "    Arch: ${ARCH}"

if [[ "$ID" != "ubuntu" && "$ID" != "debian" ]]; then
  echo "ERROR: This script targets Ubuntu or Debian. Detected: ${ID}"
  exit 1
fi

# Map OS version to the apt repo codename
if [[ "$ID" == "ubuntu" ]]; then
  UBUNTU_MAJOR=$(echo "$VERSION_ID" | cut -d. -f1)
  if [[ "$UBUNTU_MAJOR" == "22" ]]; then
    APT_CODENAME="jammy"
  elif [[ "$UBUNTU_MAJOR" == "24" ]]; then
    APT_CODENAME="noble"
  else
    echo "WARNING: Tested on Ubuntu 22.04 and 24.04. Proceeding on ${VERSION_ID}..."
    APT_CODENAME="noble"
  fi
elif [[ "$ID" == "debian" ]]; then
  VERSION_MAJOR=$(echo "$VERSION_ID" | cut -d. -f1)
  if [[ "$VERSION_MAJOR" == "12" ]]; then
    APT_CODENAME="jammy"   # Debian 12 bookworm → jammy packages
  elif [[ "$VERSION_MAJOR" == "13" ]]; then
    APT_CODENAME="noble"   # Debian 13 trixie → noble packages
  else
    echo "WARNING: Tested on Debian 12 and 13. Proceeding on ${VERSION_ID}..."
    APT_CODENAME="noble"
  fi
fi

echo "    Apt codename: ${APT_CODENAME}"

# Disk space check (~2.8 GB needed)
AVAILABLE_KB=$(df /opt --output=avail | tail -1)
if [[ "$AVAILABLE_KB" -lt $((2800 * 1024)) ]]; then
  echo "ERROR: Not enough disk space in /opt."
  echo "       Available: $((AVAILABLE_KB / 1024)) MB | Required: ~2800 MB"
  exit 1
fi

# Already installed?
if command -v simpleFoam &>/dev/null; then
  echo "==> OpenFOAM already on PATH ($(which simpleFoam)). Nothing to do."
  exit 0
fi

if [[ -f "$OF_SOURCE" ]]; then
  echo "==> OpenFOAM ${OF_VERSION} installed but not sourced. Adding to ~/.bashrc..."
  grep -qxF "source ${OF_SOURCE}" ~/.bashrc || echo "source ${OF_SOURCE}" >> ~/.bashrc
  echo "    Run: source ~/.bashrc"
  exit 0
fi

# APT repo setup
echo "==> Adding OpenFOAM apt repository..."

KEYRING="/usr/share/keyrings/openfoam-archive-keyring.gpg"
if [[ ! -f "$KEYRING" ]]; then
  wget -qO - https://dl.openfoam.org/gpg.key \
    | gpg --dearmor \
    | sudo tee "$KEYRING" > /dev/null
  echo "    GPG key saved."
fi

SOURCES="/etc/apt/sources.list.d/openfoam.list"
if [[ ! -f "$SOURCES" ]]; then
  echo "deb [signed-by=${KEYRING}] http://dl.openfoam.org/ubuntu ${APT_CODENAME} main" \
    | sudo tee "$SOURCES" > /dev/null
  echo "    APT source added."
fi

# Install
echo "==> Running apt-get update..."
sudo apt-get update -qq

echo "==> Installing openfoam${OF_VERSION} (this may take a few minutes)..."
sudo apt-get install -y "openfoam${OF_VERSION}"

# Shell setup
echo "==> Configuring shell..."
if grep -qxF "source ${OF_SOURCE}" ~/.bashrc; then
  echo "    Already in ~/.bashrc, skipping."
else
  echo "source ${OF_SOURCE}" >> ~/.bashrc
  echo "    Added to ~/.bashrc."
fi

# shellcheck disable=SC1090
source "$OF_SOURCE"

# Verify
echo "==> Verifying installation..."
ALL_OK=true
for tool in simpleFoam blockMesh foamToVTK; do
  if command -v "$tool" &>/dev/null; then
    echo "    OK      $tool -> $(which "$tool")"
  else
    echo "    MISSING $tool"
    ALL_OK=false
  fi
done

echo ""
if [[ "$ALL_OK" == true ]]; then
  echo "==> OpenFOAM ${OF_VERSION} installed successfully."
  echo "    Run 'source ~/.bashrc' to load it in your current shell."
else
  echo "WARNING: Some tools are missing. The install may be incomplete."
  exit 1
fi

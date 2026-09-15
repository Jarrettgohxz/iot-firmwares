#!/usr/bin/env bash
set -euo pipefail

#
# What this script does
# 1. Install Docker
# 2. Enable Docker service
# 3. Create symlink
#

echo "[+] Installing minimal Docker engine..."

if ! command -v docker &> /dev/null; then
    sudo apt-get update -y
    sudo apt-get install -y ca-certificates curl
    
    sudo install -m 0755 -d /etc/apt/keyrings
    curl -fsSL https://download.docker.com/linux/ubuntu/gpg | sudo gpg --dearmor -o /etc/apt/keyrings/docker.gpg --yes
    sudo chmod a+r /etc/apt/keyrings/docker.gpg

    echo \
      "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/ubuntu \
      $(. /etc/os-release && echo "$VERSION_CODENAME") stable" | sudo tee /etc/apt/sources.list.d/docker.list > /dev/null

    sudo apt-get update -y
    sudo apt-get install -y docker-ce docker-ce-cli
    
    sudo usermod -aG docker "$USER" || true
else
    echo "[+] Docker is already installed"
fi

echo "[+] Starting the Docker service..."
sudo systemctl enable --now docker


# -------------------------------------------------------------------
# Create symlink
# -------------------------------------------------------------------
SYMLINK_PATH="/usr/local/bin/iotsec.tools"
INIT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RUN_SCRIPT="${INIT_DIR}/run.sh"

# Ensure target script exists and is executable
if [[ ! -f "${RUN_SCRIPT}" ]]; then
    echo "[!] Target execution script '${RUN_SCRIPT}' does not exist."
    exit 1
fi

chmod +x "${RUN_SCRIPT}"

# Check and update symlink if missing or pointing to the wrong path
if [[ ! -L "${SYMLINK_PATH}" || "$(readlink -f "${SYMLINK_PATH}")" != "${RUN_SCRIPT}" ]]; then
    echo "[*] Setting up global symlink at ${SYMLINK_PATH}..."
    sudo ln -sf "${RUN_SCRIPT}" "${SYMLINK_PATH}"

    echo "[+] Symlink created in ${SYMLINK_PATH} -> ${RUN_SCRIPT}"
    echo "[+] You may now execute the tool by running 'iotsec.tools'."
else
    echo "[+] Global symlink already configured: ${SYMLINK_PATH}"
fi
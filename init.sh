#!/usr/bin/env bash
set -euo pipefail

IMAGE_NAME="iotsec.tools"
TAG="latest"

# -------------------------------------------------------------------
# Ensure execution from the project root directory
# -------------------------------------------------------------------
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CURRENT_DIR="${PWD}"

if [[ "${SCRIPT_DIR}" != "${CURRENT_DIR}" ]]; then
    echo "[!] You must run this script from the same directory (root directory)"
    echo "[!] Please run: cd \"${SCRIPT_DIR}\" && ./init.sh"
    exit 1
fi

if [[ ! -f "Dockerfile" ]]; then
    echo "[!] Error: No Dockerfile found in $(pwd)."
    echo "[!] Make sure 'Dockerfile' exists in the current directory."
    exit 1
fi

WORKSPACE_DIR="${CURRENT_DIR}"

echo "[+] Checking and installing Docker prerequisites..."
if ! command -v docker &> /dev/null; then
    echo "[*] Docker not found. Installing Docker engine..."
    sudo apt-get update -y
    sudo apt-get install -y ca-certificates curl
    
    sudo install -m 0755 -d /etc/apt/keyrings
    curl -fsSL https://download.docker.com/linux/ubuntu/gpg | sudo gpg --dearmor -o /etc/apt/keyrings/docker.gpg --yes
    sudo chmod a+r /etc/apt/keyrings/docker.gpg

    # Direct Ubuntu repository definition (no extra lsb-release dependency required)
    echo \
      "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/ubuntu \
      $(. /etc/os-release && echo "$VERSION_CODENAME") stable" | sudo tee /etc/apt/sources.list.d/docker.list > /dev/null

    sudo apt-get update -y
    sudo apt-get install -y docker-ce docker-ce-cliplugin
    
    # Enable non-root user execution
    sudo usermod -aG docker "$USER" || true
    echo "[+] Docker successfully installed."
else
    echo "[+] Docker is already installed."
fi


echo "[+] Building Docker Image (${IMAGE_NAME}:${TAG})..."
docker build -t "${IMAGE_NAME}:${TAG}" .

echo "[*] Mounting host directory '${WORKSPACE_DIR}' to '/workspace' in container."

# --privileged gives container hardware access for USB/JTAG/UART serial devices
# --net=host allows easy network sniffing/emulation bridging
docker run --rm -it \
    --privileged \
    --net=host \
    -v "${WORKSPACE_DIR}:/workspace" \
    --name iotsec.tools \
    "${IMAGE_NAME}:${TAG}"
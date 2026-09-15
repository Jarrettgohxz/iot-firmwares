#!/usr/bin/env bash
set -euo pipefail

#
# What this script does
# 1. Install Docker
# 2. Enable Docker service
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
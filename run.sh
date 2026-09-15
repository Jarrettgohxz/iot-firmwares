#!/usr/bin/env bash
set -euo pipefail


#
# What this script does
# 1. Create symlink from global /usr/local/bin 
# 2. Build/rebuild Docker image (depending on past builds or flag option)
# 3. Launch Docker container
#

IMAGE_NAME="iotsec.tools"
TAG="latest"
FULL_IMAGE="${IMAGE_NAME}:${TAG}"
FORCE_REBUILD=false
WORKSPACE_DIR="${PWD}"

# Resolve real path of this script (follows symlinks)
REAL_SCRIPT_PATH="$(readlink -f "${BASH_SOURCE[0]}")" 
INSTALL_DIR="$(cd "$(dirname "${REAL_SCRIPT_PATH}")" && pwd)"

# -------------------------------------------------------------------
# Display Help Menu
# -------------------------------------------------------------------
show_help() {
    cat << EOF
Usage: iotsec.tools [OPTIONS]

IoT Security Research Framework

Options:
    -d, --dir <PATH> 
    --dir=<PATH>        Specify local workspace directory to mount into /workspace inside the Docker container
                        Defaults to current working directory (\${PWD})

    -r, --rebuild       Force rebuild of the Docker image, ignoring existing cached images
    -h, --help          Display this help message and exit

Examples:
1) Launch using the current directory
    iotsec.tools                                  

2) Mount a specific local directory
    iotsec.tools -d/--dir /path/to/localdir
    iotsec.tools --dir=/path/to/localdir

3) Force rebuild and launch
    iotsec.tools -r/--rebuild                              
                
4) Rebuild image and mount custom directory
    iotsec.tools -r/--rebuild --dir=/path/to/localdir   

EOF
}

# -------------------------------------------------------------------
# Parse command-line flags
# -h/--help    -> display help menu
# -r/--rebuild -> force rebuild of Docker image
# -d/--dir     -> specify local workspace directory Docker has access to
# -------------------------------------------------------------------
while [[ $# -gt 0 ]]; do
    case "$1" in
        -h|--help)
                show_help
                exit 0
                ;;
        -r|--rebuild)
            FORCE_REBUILD=true
            shift
            ;;
        -d|--dir)
            if [[ -n "${2:-}" && ! "$2" =~ ^- ]]; then
                WORKSPACE_DIR="$2"
                shift 2
            else
                echo "[!] -d/--dir requires a valid directory path."
                exit 1
            fi
            ;;
        --dir=*)
            WORKSPACE_DIR="${1#*=}"
            shift
            ;;
        *)
            echo "[!] Unknown flag $1"
            echo "[*] Run 'iotsec.tools --help' to see available options."
            exit 1
            ;;

    esac
done

# Validate and resolve absolute path for workspace directory
if [[ ! -d "${WORKSPACE_DIR}" ]]; then
    echo "[!] Specified workspace directory '${WORKSPACE_DIR}' does not exist."
    exit 1
fi
WORKSPACE_DIR="$(cd "${WORKSPACE_DIR}" && pwd)"

# -------------------------------------------------------------------
# Locate installation root directory where Dockerfile resides
# -------------------------------------------------------------------

if [[ ! -f "${INSTALL_DIR}/Dockerfile" ]]; then
    echo "[!] No Dockerfile found in tool installation directory (${INSTALL_DIR})."
    exit 1
fi

# -------------------------------------------------------------------
# Create symlink
# -------------------------------------------------------------------
SYMLINK_PATH="/usr/local/bin/iotsec.tools"

if [[ ! -L "${SYMLINK_PATH}" || "$(readlink -f "${SYMLINK_PATH}")" != "${REAL_SCRIPT_PATH}" ]]; then
    echo "[*] Setting up global symlink at ${SYMLINK_PATH}..."
    sudo ln -sf "${REAL_SCRIPT_PATH}" "${SYMLINK_PATH}"
    sudo chmod +x "${SYMLINK_PATH}"

    echo "[+] Symlink created in ${SYMLINK_PATH}."
    echo "[+] You may now execute the tool by running 'iotsec.tools'."
fi


# -------------------------------------------------------------------
# Pre-flight Docker checks to ensure it is installed on the system
# -------------------------------------------------------------------
if ! command -v docker &> /dev/null; then
    echo "[!] Please run the init.sh script to install Docker."
    exit 1
fi

if ! docker info &> /dev/null; then
    echo "[!] Please run the init.sh script to start the Docker service."
    exit 1
fi

# -------------------------------------------------------------------
# Check that Docker image exists, else rebuild (checks flag option too)
# -------------------------------------------------------------------
IMAGE_EXISTS=$(docker images -q "${FULL_IMAGE}" 2> /dev/null)

if [[ -z "${IMAGE_EXISTS}" ]] || [[ "${FORCE_REBUILD}" == true ]]; then
    if [[ "${FORCE_REBUILD}" == true ]]; then
        echo "[*] Rebuild flag detected. Rebuilding Docker Image (${FULL_IMAGE})..."
    else
        echo "[*] Image '${FULL_IMAGE}' not found. Building for the first time..."
    fi
    docker build -t "${FULL_IMAGE}" "${INSTALL_DIR}"
else
    echo "[+] Found existing Docker image '${FULL_IMAGE}'. Skipping build step."
fi

# -------------------------------------------------------------------
# Launch Container
# -------------------------------------------------------------------
docker rm -f iotsec.tools &> /dev/null || true

echo "[*] Mounting '${WORKSPACE_DIR}' to '/workspace' directory inside container..."

docker run --rm -it \
    --privileged \
    --net=host \
    --name iotsec.tools \
    -v "${WORKSPACE_DIR}:/workspace" \
    "${FULL_IMAGE}"
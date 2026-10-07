#!/usr/bin/env bash
set -euo pipefail


#
# What this script does
# 1. Build/rebuild Docker image (depending on past builds or flag option)
# 2. Launch Docker container
#
# The image carries the tool; the mounted directory carries the data. Only the
# second is ever exposed to the container, and it is where `firmwares/` and
# `binaries/` live. The API key is forwarded from `.env`, never baked in.
#

IMAGE_NAME="iotsec.tools"
TAG="latest"
FULL_IMAGE="${IMAGE_NAME}:${TAG}"
FORCE_REBUILD=false
RUN_TESTS=false

# Resolve real path of this script (follows symlinks)
REAL_SCRIPT_PATH="$(readlink -f "${BASH_SOURCE[0]}")"
INSTALL_DIR="$(cd "$(dirname "${REAL_SCRIPT_PATH}")" && pwd)"

# The directory handed to the container as /workspace. Defaults to the
# `workspace/` folder beside this script - NOT the current directory, because
# only this one is meant to be visible to the container.
WORKSPACE_DIR="${INSTALL_DIR}/workspace"

# The user's key. Never baked into the image and never mounted: it is forwarded
# as an environment variable for the life of one container.
ENV_FILE="${INSTALL_DIR}/.env"

# -------------------------------------------------------------------
# Display Help Menu
# -------------------------------------------------------------------
show_help() {
    cat << EOF
Usage: iotsec.tools [OPTIONS]

IoT Security Research Framework

Options:
    -d, --dir <PATH>
    --dir=<PATH>        Directory to mount at /workspace inside the container.
                        Its 'firmwares/' and 'binaries/' subfolders (created if
                        missing) are what the target menus list.
                        Defaults to ${INSTALL_DIR}/workspace

    -t, --test          Run the test suite inside the container and exit
    -r, --rebuild       Force rebuild of the Docker image, ignoring existing cached images
    -h, --help          Display this help message and exit

Configuration:
    The API key is read from ${ENV_FILE}
    Copy '.env.example' to '.env' and fill it in. It is forwarded with
    --env-file for the life of the container; it is never baked into the image.

Examples:
1) Launch with the default workspace
    iotsec.tools

2) Mount a specific local directory
    iotsec.tools -d/--dir /path/to/localdir
    iotsec.tools --dir=/path/to/localdir

3) Force rebuild and launch
    iotsec.tools -r/--rebuild

4) Rebuild image and mount custom directory
    iotsec.tools -r/--rebuild --dir=/path/to/localdir

5) Run the tests inside the container (no rebuild unless -r is given)
    iotsec.tools --test
    iotsec.tools --rebuild --test

EOF
}

# -------------------------------------------------------------------
# Parse command-line flags
# -h/--help    -> display help menu
# -r/--rebuild -> force rebuild of Docker image
# -d/--dir     -> specify local workspace directory Docker has access to
# -t/--test    -> run the test suite in the container instead of the REPL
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
        -t|--test)
            RUN_TESTS=true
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

# The two folders the target menus list. Created here rather than in the image
# because the mount hides whatever the image put at /workspace - an empty
# `firmwares/` on the host is the only version the container can see.
mkdir -p "${WORKSPACE_DIR}/firmwares" "${WORKSPACE_DIR}/binaries"

# -------------------------------------------------------------------
# Locate installation root directory where Dockerfile resides
# -------------------------------------------------------------------

if [[ ! -f "${INSTALL_DIR}/Dockerfile" ]]; then
    echo "[!] No Dockerfile found in tool installation directory (${INSTALL_DIR})."
    exit 1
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
# Assemble the environment the container is given
#
# A missing .env is NOT fatal: everything except the LLM works without it, and
# refusing to start would make the tool unusable for the modules that never
# call a model. The key is reported as unset at the prompt instead.
# -------------------------------------------------------------------
ENV_ARGS=()
if [[ -f "${ENV_FILE}" ]]; then
    ENV_ARGS=(--env-file "${ENV_FILE}")
else
    echo "[!] No '${ENV_FILE}'. The LLM commands will report it as unset."
    echo "    Copy '.env.example' to '.env' and fill in IOTSEC_API_KEY."
fi

# -------------------------------------------------------------------
# Run the tests, if asked, instead of the REPL
# -------------------------------------------------------------------
if [[ "${RUN_TESTS}" == true ]]; then
    echo "[*] Running the test suite in the container..."
    docker rm -f iotsec.tools &> /dev/null || true
    exec docker run --rm \
        --name iotsec.tools \
        -v "${WORKSPACE_DIR}:/workspace" \
        "${ENV_ARGS[@]}" \
        --entrypoint python3 \
        "${FULL_IMAGE}" -m unittest discover -s tests -t .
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
    "${ENV_ARGS[@]}" \
    "${FULL_IMAGE}"

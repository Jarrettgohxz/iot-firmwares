
# ==========================================
# BINWALK + relevant custom firmware unpacker dependencies
# ========================================

# REFERENCES 
# https://github.com/ReFirmLabs/binwalk
# https://github.com/onekey-sec/sasquatch (general purpose firmware unpacker for custom compressions algorithms, etc.)
# https://github.com/askac/dumpifs (QNX Neutrino RTOS - automative/industrial IoT)
# https://github.com/lzfse/lzfse (Apple's LZFSE compression format - iOS/macOS)
# https://github.com/Lekensteyn/dmg2img (for Apple Disk Image /dmg firmware files)
# https://github.com/marin-m/vmlinux-to-elf (to obtain .elf file from kernel image - eg. uImage, vmlinux)

# ------------------------------------------
# Compile binaries and fast build
# ------------------------------------------

FROM ubuntu:25.04 AS binwalk-builder

ENV DEBIAN_FRONTEND=noninteractive
ARG BUILD_DIR="/tmp"
ARG SASQUATCH_URL="https://github.com/onekey-sec/sasquatch/releases/download/sasquatch-v4.5.1-5/"

RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates curl git build-essential clang zlib1g-dev \
    liblz4-dev libsrecord-dev liblzma-dev liblzo2-dev libucl-dev libbz2-dev libssl-dev pkg-config

# Download Sasquatch and clone source tools
RUN curl -L -o "${BUILD_DIR}/sasquatch.deb" "${SASQUATCH_URL}sasquatch_1.0_$(dpkg --print-architecture).deb" \
    && git clone https://github.com/askac/dumpifs.git ${BUILD_DIR}/dumpifs \
    && git clone https://github.com/lzfse/lzfse.git ${BUILD_DIR}/lzfse \
    && git clone https://github.com/Lekensteyn/dmg2img.git ${BUILD_DIR}/dmg2img

# Build C/C++ native binaries
RUN make -C ${BUILD_DIR}/dumpifs dumpifs \
    && make -C ${BUILD_DIR}/lzfse install \
    && make -C ${BUILD_DIR}/dmg2img dmg2img vfdecrypt HAVE_LZFSE=1

# Install Rust and build Binwalk v3
RUN curl https://sh.rustup.rs -sSf | sh -s -- -y && \
    . /root/.cargo/env && \
    git clone https://github.com/ReFirmLabs/binwalk.git ${BUILD_DIR}/binwalk && \
    cd ${BUILD_DIR}/binwalk && cargo build --release

# ------------------------------------------
# Final Binwalk environment
# ------------------------------------------
FROM ubuntu:25.04

ENV DEBIAN_FRONTEND=noninteractive
ENV BINWALK_RM_EXTRACTION_SYMLINK=1

# Copy fast Python installer (uv)
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/
ENV UV_SYSTEM_PYTHON=1 UV_BREAK_SYSTEM_PACKAGES=1

# Copy compiled binaries from Stage 1
COPY --from=binwalk-builder /tmp/sasquatch.deb /tmp/sasquatch.deb
COPY --from=binwalk-builder /usr/local/bin/lzfse \
                        /tmp/dumpifs/dumpifs \
                        /tmp/dmg2img/dmg2img \
                        /tmp/dmg2img/vfdecrypt \
                        /tmp/binwalk/target/release/binwalk \
                        /usr/local/bin/

# Install runtime unpackers and firmware utilities
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates curl wget git python3 python3-dev python3-pip clang \
    7zip zstd srecord tar unzip sleuthkit cabextract \
    lz4 lzop unrar unyaffs cpio device-tree-compiler \
    zlib1g liblz4-1 liblzma5 liblzo2-2 libucl1 libbz2-1.0 \
    && dpkg -i /tmp/sasquatch.deb && rm /tmp/sasquatch.deb \
    && CC=clang uv pip install uefi_firmware jefferson ubi-reader git+https://github.com/marin-m/vmlinux-to-elf \
    && apt-get purge clang -y && apt autoremove -y \
    && rm -rf /var/lib/apt/lists/*


# ==========================================
# Python dependencies
# ========================================

RUN pip install --no-cache-dir --break-system-packages prompt_toolkit rich litellm


WORKDIR /workspace
ENTRYPOINT ["python3", "/workspace/main.py"]
# CMD ["/bin/bash"]


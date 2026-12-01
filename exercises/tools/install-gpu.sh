#!/usr/bin/env bash
# Install the NVIDIA GPU driver and the NVIDIA Container Toolkit on the workshop
# host, so containers (FlowXer in exercise 10) can open NVENC/CUDA. Run once, on
# the GPU host (g4dn/g5), over SSH. Copy it over from your laptop first, since the
# host's repo clone may not contain it:
#
#   scp -i ~/.ssh/id_ed25519 exercises/tools/install-gpu.sh ubuntu@<gpu-eip>:~/
#   sudo bash ~/install-gpu.sh
#
# The driver builds a DKMS kernel module (a few minutes) and usually needs one
# reboot before it loads; this script tells you whether a reboot is still required.
#
# Idempotent: re-running after a reboot just verifies the toolkit and GPU are live.
set -euxo pipefail
export DEBIAN_FRONTEND=noninteractive

if ! lspci 2>/dev/null | grep -qi nvidia; then
  echo "No NVIDIA GPU found on this host. Deploy the opt-in GPU host:" >&2
  echo "  uv run cdk deploy AwsMxlHandsOnGpu -c gpu=true -c ip=\$(curl -s https://checkip.amazonaws.com)/32" >&2
  exit 1
fi

# --- Headless server driver (no X; compute + NVENC/NVDEC) ---
# nvidia-smi as a *command* implies a driver package is installed (the module may
# still need a reboot to load — that is handled at the end).
if ! command -v nvidia-smi >/dev/null 2>&1; then
  apt-get update
  apt-get install -y ubuntu-drivers-common
  # First try the distro's recommendation. On some AMIs this exits 0 without
  # installing anything, so we verify a driver package landed and, if not, pick
  # the newest available headless "-server" driver for the detected GPU.
  ubuntu-drivers install --gpgpu || true
  if ! dpkg-query -W -f='${Status}\n' 'nvidia-driver-*-server' 2>/dev/null \
      | grep -q '^install ok installed'; then
    # Parse `ubuntu-drivers devices` for offered proprietary -server drivers
    # (e.g. nvidia-driver-580-server) and take the highest version number.
    driver=$(ubuntu-drivers devices 2>/dev/null \
      | grep -oE 'nvidia-driver-[0-9]+-server\b' | sort -t- -k3 -n | tail -1)
    # Last-resort pin to a version known to exist on Ubuntu 24.04.
    apt-get install -y "${driver:-nvidia-driver-580-server}"
  fi
fi

# --- NVIDIA Container Toolkit (lets Docker expose the GPU to containers) ---
if ! command -v nvidia-ctk >/dev/null 2>&1; then
  install -d -m 0755 /usr/share/keyrings
  curl -fsSL https://nvidia.github.io/libnvidia-container/gpgkey \
    | gpg --dearmor -o /usr/share/keyrings/nvidia-container-toolkit-keyring.gpg
  curl -fsSL https://nvidia.github.io/libnvidia-container/stable/deb/nvidia-container-toolkit.list \
    | sed 's#deb https://#deb [signed-by=/usr/share/keyrings/nvidia-container-toolkit-keyring.gpg] https://#g' \
    > /etc/apt/sources.list.d/nvidia-container-toolkit.list
  apt-get update
  apt-get install -y nvidia-container-toolkit
fi
nvidia-ctk runtime configure --runtime=docker
systemctl restart docker

# --- Verify, or ask for a reboot if the module is not live yet ---
modprobe nvidia 2>/dev/null || true
if nvidia-smi >/dev/null 2>&1; then
  echo "GPU is live:"
  nvidia-smi --query-gpu=name,driver_version --format=csv,noheader
  echo "Confirming the container runtime sees it..."
  docker run --rm --gpus all ubuntu nvidia-smi --query-gpu=name --format=csv,noheader
  echo "GPU ready. Proceed with exercise 10."
else
  echo "Driver installed but the kernel module is not loaded yet."
  echo "Reboot once, reconnect, and re-run this script to verify: sudo reboot"
fi

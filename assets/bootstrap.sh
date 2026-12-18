# MXL hands-on host bootstrap.
#
# Installs Docker, the tmpfs MXL domain, an XFCE desktop, Firefox, and Amazon
# DCV (headless virtual session), then clones the hands-on repo and pre-pulls
# the exercise images. Runs as root under cloud-init.
#
# Expects these to be exported before it runs (CDK prepends them):
#   AWS_DEFAULT_REGION, DCV_SECRET_ARN, MXL_TMPFS_SIZE
set -euxo pipefail
export DEBIAN_FRONTEND=noninteractive

TMPFS_SIZE="${MXL_TMPFS_SIZE:-2G}"

# --- Base packages: Docker, compose, tooling ---
apt-get update
apt-get install -y docker.io docker-compose-v2 git curl unzip gnupg dbus-x11 jq
usermod -aG docker ubuntu
systemctl enable --now docker

# --- AWS CLI v2 (to read the DCV password secret) ---
curl -fsSL "https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip" -o /tmp/awscliv2.zip
unzip -q /tmp/awscliv2.zip -d /tmp
/tmp/aws/install
rm -rf /tmp/aws /tmp/awscliv2.zip

# --- MXL domain on tmpfs (mirrors the repo's Linux prep) ---
if ! grep -q '/Volumes/mxl' /etc/fstab; then
  echo "tmpfs /Volumes/mxl tmpfs defaults,noatime,size=${TMPFS_SIZE},uid=1000,gid=1000,mode=0755 0 0" >> /etc/fstab
fi
mkdir -p /Volumes/mxl
findmnt -rno TARGET /Volumes/mxl >/dev/null 2>&1 || mount /Volumes/mxl
# tmpfs is wiped on every reboot, so recreate the per-exercise sub-domains on
# each boot via systemd-tmpfiles (runs after the mount). Without this, a reboot
# leaves /Volumes/mxl mounted but empty and the exercise compose volumes fail.
cat >/etc/tmpfiles.d/mxl-domain.conf <<'EOF'
d /Volumes/mxl/domain_1 0755 1000 1000 -
d /Volumes/mxl/domain_2 0755 1000 1000 -
EOF
systemd-tmpfiles --create /etc/tmpfiles.d/mxl-domain.conf
chown -R 1000:1000 /Volumes/mxl

# --- System tuning the mxl-stack functions need (the CBC exercises did not) ---
# 1) inotify: every MXL flow a function reads costs one inotify instance; the
#    default (128, counted per uid, and all functions run as uid 1000) is too low
#    once several functions share a domain. See mxl-stack docs/requirements.md.
cat >/etc/sysctl.d/99-mxl.conf <<'EOF'
fs.inotify.max_user_instances = 1024
fs.inotify.max_user_watches = 524288
EOF
sysctl --system

# 2) TAI clock: MXL derives grain positions from CLOCK_TAI and needs the kernel
#    TAI-UTC offset set (currently 37 s) or every grain index is 37 s off. With no
#    PTP grandmaster, chrony with `leapsectz right/UTC` sets the offset from the tz
#    leap-second list (the no-PTP path in docs/requirements.md). chrony replaces
#    systemd-timesyncd on Ubuntu. adjtimex lets us verify the offset.
apt-get install -y chrony adjtimex
if ! grep -q '^leapsectz' /etc/chrony/chrony.conf; then
  echo 'leapsectz right/UTC' >> /etc/chrony/chrony.conf
fi
systemctl enable --now chrony
# adjtimex --print | grep 'TAI offset' should read 37 once chrony has stepped the
# clock (may take a few seconds after boot).

# --- Desktop (XFCE); the DCV virtual session runs the user's xsession ---
apt-get install -y xfce4 xfce4-goodies
echo 'xfce4-session' > /home/ubuntu/.xsession
chown ubuntu:ubuntu /home/ubuntu/.xsession

# Stop the "Authentication is required to create a color managed device"
# polkit prompt that colord raises on a headless desktop with no real displays.
cat >/etc/polkit-1/rules.d/49-colord-no-auth.rules <<'EOF'
polkit.addRule(function(action, subject) {
  if (action.id.indexOf("org.freedesktop.color-manager.") === 0) {
    return polkit.Result.YES;
  }
});
EOF

# --- Firefox from Mozilla's APT repo (avoids the snap transitional package) ---
install -d -m 0755 /etc/apt/keyrings
curl -fsSL https://packages.mozilla.org/apt/repo-signing-key.gpg \
  -o /etc/apt/keyrings/packages.mozilla.org.asc
echo "deb [signed-by=/etc/apt/keyrings/packages.mozilla.org.asc] https://packages.mozilla.org/apt mozilla main" \
  > /etc/apt/sources.list.d/mozilla.list
printf 'Package: *\nPin: origin packages.mozilla.org\nPin-Priority: 1000\n' \
  > /etc/apt/preferences.d/mozilla
apt-get update
apt-get install -y firefox

# --- Amazon DCV: server + virtual X (nice-xdcv) + web viewer ---
# Pin the exact DCV version in production instead of the "latest" tarball.
cd /tmp
curl -fsSL https://d1uj6qtbmh3dt5.cloudfront.net/NICE-GPG-KEY -o NICE-GPG-KEY
gpg --import NICE-GPG-KEY
curl -fsSLO https://d1uj6qtbmh3dt5.cloudfront.net/nice-dcv-ubuntu2404-x86_64.tgz
tar xzf nice-dcv-ubuntu2404-x86_64.tgz
cd nice-dcv-*-ubuntu2404-x86_64
apt-get install -y \
  ./nice-dcv-server_*.deb \
  ./nice-xdcv_*.deb \
  ./nice-dcv-web-viewer_*.deb
cd /
rm -rf /tmp/nice-dcv-*

# --- DCV/PAM auth: set the 'ubuntu' password from Secrets Manager ---
DCV_PW="$(aws secretsmanager get-secret-value \
  --region "${AWS_DEFAULT_REGION}" --secret-id "${DCV_SECRET_ARN}" \
  --query SecretString --output text)"
echo "ubuntu:${DCV_PW}" | chpasswd
unset DCV_PW

# --- Start DCV and auto-create a VIRTUAL session (headless, CPU encode) ---
systemctl enable --now dcvserver
cat >/etc/systemd/system/dcv-session.service <<'EOF'
[Unit]
Description=Create the DCV virtual session for the workshop
After=dcvserver.service
Requires=dcvserver.service
[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/bin/dcv create-session --type virtual --owner ubuntu workshop
ExecStop=/usr/bin/dcv close-session workshop
[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable --now dcv-session.service

# --- Clone the hands-on repo (as ubuntu) and pre-pull images (as root) ---
# Pin to a tested commit so the exercise-4 SPX overlay below stays valid.
# Leave empty to track the default branch (the overlay may then drift).
MXL_HANDS_ON_COMMIT="389986d6ba61be59e01480b1faf6f27f3f2dcf21"  # pragma: allowlist secret (public git SHA)
sudo -u ubuntu git clone https://github.com/cbcrc/mxl-hands-on.git /home/ubuntu/mxl-hands-on
if [ -n "${MXL_HANDS_ON_COMMIT}" ]; then
  sudo -u ubuntu git -C /home/ubuntu/mxl-hands-on checkout "${MXL_HANDS_ON_COMMIT}"
fi

# --- Pre-seed the exercise-4 SPX project (ready-to-play graphic) ---
# SPX ships the softpix template pack but an EMPTY DATAROOT, so attendees land
# on a blank "Choose a project" list and the keyer overlay is transparent. Seed
# a project "mxl" with the NAME_LEFT lower-third already in a rundown, so the
# project appears in the list and only needs PLAY. exercise-4's start.sh extracts
# the SPX tarball with `tar --skip-old-files`, so these pre-placed files survive
# (the tarball's DATAROOT is empty and carries none of these paths).
SPX_PROJECT_DIR=/home/ubuntu/mxl-hands-on/docker/exercise-4/data/spx-server/DATAROOT/mxl
mkdir -p "${SPX_PROJECT_DIR}/data"
cat >"${SPX_PROJECT_DIR}/profile.json" <<'JSON'
{
  "projectFormat": "SPX",
  "warning": "Modifications done in the SPX will overwrite this file.",
  "copyright": "(c) 2020- SPX Graphics (https://spx.graphics)",
  "templates": [
    {
      "description": "Namestrap left",
      "playserver": "OVERLAY",
      "playchannel": "1",
      "playlayer": "5",
      "webplayout": "5",
      "out": "manual",
      "dataformat": "json",
      "uicolor": "3",
      "DataFields": [
        { "field": "comment", "ftype": "textfield", "title": "Nickname of this item on the rundown", "value": "Workshop lower-third" },
        { "field": "f0", "ftype": "textfield", "title": "Fullname", "value": "MXL Workshop" },
        { "field": "f1", "ftype": "textfield", "title": "Title", "value": "Dynamic Media Facilities -" },
        { "field": "f2", "ftype": "textfield", "title": "Company or location", "value": "Media Exchange Layer" },
        { "field": "f99", "ftype": "filelist", "title": "Visual theme", "assetfolder": "./themes/", "extension": "css", "value": "./themes/Default.css" }
      ],
      "onair": "false",
      "relpath": "/softpix/html/Template_Pack_1.3.2/NAME_LEFT.html"
    }
  ]
}
JSON
cat >"${SPX_PROJECT_DIR}/data/AWS DMF MXL.json" <<'JSON'
{
  "warning": "Modifications done in the SPX will overwrite this file.",
  "copyright": "(c) 2020- SPX Graphics (https://spx.graphics)",
  "projectFormat": "SPX",
  "rundown": "AWS DMF MXL",
  "templates": [
    {
      "description": "Namestrap left",
      "playserver": "OVERLAY",
      "playchannel": "1",
      "playlayer": "5",
      "webplayout": "5",
      "out": "manual",
      "dataformat": "json",
      "uicolor": "3",
      "DataFields": [
        { "field": "comment", "ftype": "textfield", "title": "Nickname of this item on the rundown", "value": "Workshop lower-third" },
        { "field": "f0", "ftype": "textfield", "title": "Fullname", "value": "MXL Workshop" },
        { "field": "f1", "ftype": "textfield", "title": "Title", "value": "Dynamic Media Facilities -" },
        { "field": "f2", "ftype": "textfield", "title": "Company or location", "value": "Media Exchange Layer" },
        { "field": "f99", "ftype": "filelist", "title": "Visual theme", "assetfolder": "./themes/", "extension": "css", "value": "./themes/Default.css" }
      ],
      "onair": false,
      "relpath": "/softpix/html/Template_Pack_1.3.2/NAME_LEFT.html",
      "itemID": "0501"
    }
  ]
}
JSON
# SPX runs as uid/gid 1000; match so it can read/rewrite the project.
chown -R 1000:1000 /home/ubuntu/mxl-hands-on/docker/exercise-4/data/spx-server/DATAROOT

cd /home/ubuntu/mxl-hands-on/docker
for ex in exercise-*; do (cd "$ex" && docker compose pull || true); done

# --- NVIDIA GPU driver: NOT installed here ---
# The GPU driver + NVIDIA Container Toolkit (FlowXer, exercise 10 only) are
# installed interactively in that exercise via exercises/tools/install-gpu.sh,
# not at boot: the driver commonly needs a reboot before its kernel module
# loads, which is cleaner as a deliberate step than a best-effort in cloud-init.
# Exercises 1-9 are CPU-only and need none of it. The mxl-stack image pull below
# still fetches the FlowXer image (pulling needs no GPU) so it is ready to run.

# --- mxl-stack single-host: clone, configure .env, pre-pull all images ---
# The mxl-stack exercises (6-10) run from this stack, separate from the CBC repo
# above. We pull the core chain, the extras (SRT gateway, colour corrector) and
# the FlowXer profile so a fresh host has every image for exercises 6-10.
# HOST_IP must be a real IPv4 the on-host DCV browser and the NMOS nodes reach;
# the instance's private IPv4 (from IMDSv2) is on-host and never internet-exposed.
IMDS_TOKEN="$(curl -sX PUT 'http://169.254.169.254/latest/api/token' \
  -H 'X-aws-ec2-metadata-token-ttl-seconds: 300')"
HOST_IP="$(curl -s -H "X-aws-ec2-metadata-token: ${IMDS_TOKEN}" \
  http://169.254.169.254/latest/meta-data/local-ipv4)"
sudo -u ubuntu git clone https://github.com/LeeO86/mxl-stack.git /home/ubuntu/mxl-stack
STACK_DIR=/home/ubuntu/mxl-stack/compose/single-host
sudo -u ubuntu cp "${STACK_DIR}/example.env" "${STACK_DIR}/.env"
sudo -u ubuntu sed -i "s|^HOST_IP=.*|HOST_IP=${HOST_IP}|" "${STACK_DIR}/.env"
# FLOWXER_API_TOKEN stays empty: this host is private (SSH/DCV only). Set it in
# .env before exposing the stack on any shared network (see exercise 10).
(cd "${STACK_DIR}" && docker compose --profile extras --profile flowxer pull || true)

# --- mxl-api-bench: clone and pre-pull the published image (exercise 12) ---
# A benchmarking/diagnostics UI that exposes all 42 MXL C ABI calls as queueable
# steps across parallel lanes and times each call (duration_us). CPU-only, one web
# UI on 9607 reached from the on-host DCV browser (loopback), so no new ingress.
# We use the PUBLISHED image via docker-compose.published.yml, so there is NO SDK
# source build here (unlike the mxl-tools image below). The published compose binds
# a host domain dir and expects a domain_def.json in it; exercise 12 seeds that per
# session (tmpfs is wiped on reboot), so nothing domain-related is done at boot.
MXL_API_BENCH_COMMIT="ed244d94ed13c393d03d352ce6446247148f820f"  # pragma: allowlist secret (public git SHA) gitleaks:allow
sudo -u ubuntu git clone https://github.com/cbcrc/mxl-api-bench.git /home/ubuntu/mxl-api-bench
if [ -n "${MXL_API_BENCH_COMMIT}" ]; then
  sudo -u ubuntu git -C /home/ubuntu/mxl-api-bench checkout "${MXL_API_BENCH_COMMIT}"
fi
(cd /home/ubuntu/mxl-api-bench && docker compose -f docker-compose.published.yml pull || true)

# --- Build the exercise-5 tools image in the background ---
# mxl-info / mxl-video-probe / mxl-data-probe / mxl-gst-sink are not in the CBC
# images. We build them from the SDK's own example image. Pinned to a specific
# commit on main (mxl-video-probe post-dates v1.1.0). The build takes ~15-20 min,
# so it runs detached and does NOT block first boot or exercises 1-4.
# Progress: /var/log/mxl-tools-build.log. The image is tagged mxl-tools:latest.
MXL_TOOLS_COMMIT="6e654e2e2741c6adaece1a26b0a4c46cebacd319"  # pragma: allowlist secret (public git SHA)
cat >/usr/local/bin/build-mxl-tools.sh <<EOF
#!/bin/bash
set -euxo pipefail
if docker image inspect mxl-tools:latest >/dev/null 2>&1; then
  echo "mxl-tools:latest already present; skipping build."
  exit 0
fi
rm -rf /tmp/mxl-src
git clone https://github.com/dmf-mxl/mxl.git /tmp/mxl-src
git -C /tmp/mxl-src checkout ${MXL_TOOLS_COMMIT}
docker build --target mxl -t mxl-tools:base -f /tmp/mxl-src/examples/Dockerfile /tmp/mxl-src
# The Rust mxlsink dlopens libmxl from a build-time path baked into the plugin
# and the runtime image runs as a non-root user that cannot traverse /root.
# Symlink libmxl there and open the path so mxlsink loads unprivileged (amd64).
mkdir -p /tmp/mxl-wrap
printf '%s\n' \
  'FROM mxl-tools:base' \
  'USER root' \
  'RUN mkdir -p /root/mxl/build/Linux-Clang-Release/lib && ln -sf /usr/lib/x86_64-linux-gnu/libmxl.so /root/mxl/build/Linux-Clang-Release/lib/libmxl.so && chmod o+x /root && chmod -R o+rX /root/mxl' \
  'USER mxl' > /tmp/mxl-wrap/Dockerfile
docker build -t mxl-tools:latest /tmp/mxl-wrap
echo "mxl-tools:latest build complete."
EOF
chmod +x /usr/local/bin/build-mxl-tools.sh
setsid bash -c '/usr/local/bin/build-mxl-tools.sh' >/var/log/mxl-tools-build.log 2>&1 &

echo "MXL hands-on host bootstrap complete (mxl-tools image building in background)."

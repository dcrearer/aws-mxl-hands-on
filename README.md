# aws-mxl-hands-on

A single EC2 host for running the [CBC MXL hands-on](https://github.com/cbcrc/mxl-hands-on)
exercises on AWS, provisioned with AWS CDK (Python). The instance bootstraps
Docker, the tmpfs MXL domain, an XFCE desktop, Firefox, and Amazon DCV, then
pre-pulls the exercise images. You view the WebRTC output in a browser **on the
instance** over a DCV session, so no media ports are ever exposed to the
internet — only SSH, scoped to your IP, for the DCV tunnel.

## Stacks

| Stack | Contents |
|-------|----------|
| `AwsMxlHandsOnNetwork` | Single-AZ VPC, one public subnet, no NAT |
| `AwsMxlHandsOnSecurity` | Instance role (DCV license + SSM), DCV password secret, security group (SSH from your IP only) |
| `AwsMxlHandsOnCompute` | The EC2 host, gp3 root volume, Elastic IP, bootstrap user-data |
| `AwsMxlHandsOnMediaConnect` | **Opt-in** (`-c mediaconnect=true`): the exercise-11 SRT contribution flow (billed per flow-hour) |

## What the host bootstrap provisions

On first boot (`assets/bootstrap.sh`, runs unattended via cloud-init), the host sets up:

- Docker + compose, and the `/Volumes/mxl` tmpfs MXL domain (`domain_1`, `domain_2`).
- XFCE desktop, Firefox, and Amazon DCV (headless virtual session) for the WebRTC viewing in exercises 3-4 and 6-10.
- `jq`, and a colord polkit rule that suppresses the DCV color-device auth prompt.
- **inotify limits and a TAI-disciplined clock** (`chrony` with `leapsectz right/UTC`): the mxl-stack functions derive grain positions from `CLOCK_TAI` and need the 37 s kernel offset set, which the CBC-only path did not require.
- A clone of `cbcrc/mxl-hands-on` at `~/mxl-hands-on` and a `docker compose pull` of the exercise 1-4 images.
- A clone of `LeeO86/mxl-stack` at `~/mxl-stack`, its single-host `.env` written with this host's private IP, and a `docker compose pull` of the core, extras and FlowXer images (exercises 6-10). The FlowXer image is pulled even on the CPU host so it is ready once a GPU is added.
- A clone of `cbcrc/mxl-api-bench` at `~/mxl-api-bench` and a pull of its **published** image (`docker-compose.published.yml`) for exercise 12 — no SDK source build, unlike the tools image below.

The NVIDIA GPU driver is **not** installed at boot — exercise 10 installs it
interactively (`exercises/tools/install-gpu.sh`), because the driver usually needs
a reboot. Exercises 1-9 are CPU-only and need none of it.
- A **background build of `mxl-tools:latest`** (the exercise 5 probe tools, pinned SDK commit) — logged to `/var/log/mxl-tools-build.log`; ~15-20 min, does not block boot. No manual build needed on a fresh host.

Watch first boot with `tail -f /var/log/cloud-init-output.log`; `cloud-init status --wait` returns `done` when the bootstrap (minus the detached tools build) finishes.

## Prerequisites

- [uv](https://docs.astral.sh/uv/), the AWS CDK CLI, and AWS credentials.
- IAM permission `ec2-instance-connect:SendSSHPublicKey` for how you connect.

## Deploy

```bash
uv sync
export CDK_DEFAULT_ACCOUNT=$(aws sts get-caller-identity --query Account --output text)

uv run cdk bootstrap            # once per account/region
uv run cdk deploy --all -c ip=$(curl -s https://checkip.amazonaws.com)/32
```

Context knobs (all optional except `ip`):

| `-c` key | Default | Notes |
|----------|---------|-------|
| `ip` | `127.0.0.1/32` (placeholder) | Your `/32`; the only SSH ingress |
| `region` | `us-west-2` | Must match the DCV license bucket region |
| `instance_type` | `c5.2xlarge` | Covers exercises 1-9. Use `g5.xlarge` (or `g4dn.xlarge`) for FlowXer in exercise 10 |
| `root_volume_gb` | `80` | gp3, encrypted |
| `tmpfs_size` | `4G` | Size of the `/Volumes/mxl` MXL domain |
| `mediaconnect` | `false` | Set `true` to deploy the exercise-11 MediaConnect flow (billed per hour) |
| `contributor_cidr` | = `ip` | `/32` allowed to push the SRT contribution feed (ex 11) |
| `mediaconnect_return` | `false` | Also deploy the MXL→SRT return flow (ex 11, doubles flow cost) |
| `mediaconnect_encryption` | `true` | SRT AES-256 passphrase encryption on the flow (ex 11) |

## Connect and run

The stack prints the exact commands as outputs. In short:

```bash
# 1. push an ephemeral key and open the DCV tunnel
aws ec2-instance-connect send-ssh-public-key --region <region> \
  --instance-id <id> --instance-os-user ubuntu \
  --ssh-public-key file://~/.ssh/id_ed25519.pub
ssh -L 8443:localhost:8443 ubuntu@<public-ip>

# 2. get the DCV login password (user: ubuntu)
aws secretsmanager get-secret-value --region <region> \
  --secret-id <arn> --query SecretString --output text
```

Open `https://localhost:8443` (accept the self-signed cert), log in as `ubuntu`,
then on the XFCE desktop:

```bash
cd ~/mxl-hands-on/docker/exercise-3 && docker compose up -d
# in the on-host Firefox: http://localhost:9601  (WebRTC player)
```

Because the browser is on the instance, mediamtx's WebRTC media stays on
loopback — no `MTX_WEBRTCADDITIONALHOSTS` edit and no UDP ingress needed.

## Exercises

Step-by-step labs adapted to this host live in [`exercises/`](exercises/readme.md).
Exercises 1-5 are the CBC MXL hands-on exercises with the setup steps rewritten for
our bootstrapped EC2 + DCV environment (no clone, no RAM-disk creation, no image
pull). Exercises 1, 2 and 5 are CLI-only over SSH; 3 and 4 add WebRTC viewing in the
DCV desktop browser.

Exercises 6-11 are new and built on the [`LeeO86/mxl-stack`](https://github.com/LeeO86/mxl-stack)
single-host stack (also pre-provisioned at `~/mxl-stack`): standing up the NMOS
registry and crosspoint, routing MXL flows over IS-05, SRT contribution with the SRT
gateway, audio mixing and scopes, (GPU-only) vision mixing with FlowXer, and fronting
the SRT gateway with an AWS Elemental MediaConnect flow (the opt-in stack above).

Exercise 12 is a standalone CBC tool, [`cbcrc/mxl-api-bench`](https://github.com/cbcrc/mxl-api-bench)
(pre-provisioned at `~/mxl-api-bench`): a web UI that exercises all 42 MXL C ABI
calls across parallel lanes and times each one, for probing the SDK itself.

## Test and scan

```bash
uv run pytest
uvx ruff check . && uvx ruff format --check .
ash --mode local            # or the ASH MCP scan_directory tool
```

## Caveats

- **Pin the DCV version** in `assets/bootstrap.sh` instead of the `latest` tarball.
- **`g4dn` for hardware encode**: the default `c5.2xlarge` uses a DCV *virtual*
  session with CPU encode. For a GPU box, install the NVIDIA driver and switch
  to a *console* session to actually use hardware encode.
- **FlowXer (exercise 10) needs a GPU host**: deploy with `-c instance_type=g5.xlarge`
  (or `g4dn.xlarge`), then install the driver with `exercises/tools/install-gpu.sh`
  as exercise 10 describes (a reboot is usually needed). The engine uses the GPU
  directly, so the DCV *virtual* session (CPU) is fine for viewing and you need not
  switch to a console session.
- First boot runs a multi-minute bootstrap; `tail -f /var/log/cloud-init-output.log`
  to watch it. Bake an EC2 Image Builder AMI if you provision this often.

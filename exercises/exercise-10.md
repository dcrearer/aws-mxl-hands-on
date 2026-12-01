# Exercise 10 — vision mixing with FlowXer (GPU host)

## Synopsis

FlowXer is a GPU vision mixer: mix/effects banks (MEs), keyers, DME boxes, clip
players, stingers and transitions, all driven over HTTP with a web console. Its
media engine runs on an NVIDIA GPU, so this exercise adds a dedicated GPU host —
the one lab that does not run on the default `c5.2xlarge` base host. It is
deployed as a separate, opt-in stack beside the base host (see Prerequisites),
not by resizing the base host.

```
test-player out 1 ─► FlowXer live input 1 -─┐
test-player out 2 ─► FlowXer live input 2 -─┼─ ME 1 ─► PGM video ─► multiviewer / monitor
                                            │          PGM audio
                        keyers / DME / transitions
```

## Prerequisites — a GPU instance with the driver installed

Unlike exercises 1-9, this one needs a GPU **and** the NVIDIA driver, which the
host bootstrap deliberately does **not** install (the driver usually needs a
reboot, so it is a step you run here rather than a silent best-effort at boot).

This exercise provisions a **second, opt-in host** (`AwsMxlHandsOnGpu`) that runs
*alongside* your existing base host — it does **not** swap the base host's instance
type. That matters: the base host keeps its Elastic IP (so an exercise-11
MediaConnect allow-list referencing it is never disturbed), and nothing on the base
host is destroyed. The GPU host is billed only while it exists, so you tear it down
after the lab.

1. Deploy the GPU host with `-c gpu=true`. It defaults to a `g4dn.xlarge` (T4),
   chosen for its wider availability; override with `-c gpu_instance_type=g5.xlarge`
   (A10G) if you want the faster card and it has capacity in your AZ — both are
   datacentre cards with no NVENC session limit. `--outputs-file` saves this
   host's SSH / DCV commands and Elastic IP so you can read them back easily:
   ```sh
   uv run cdk deploy AwsMxlHandsOnGpu -c gpu=true \
     -c ip=$(curl -s https://checkip.amazonaws.com)/32 --outputs-file gpu-outputs.json
   ```
   The stack shares the base VPC, security group and DCV password.
   **SSH and DCV into the GPU host** (the `*Cmd` outputs of `AwsMxlHandsOnGpu`),
   not the base host — every step below runs on the GPU host.

   > **EC2 Instance Connect keys are ephemeral (~60s) and do not survive a
   > reboot.** Push a fresh key immediately before *every* SSH or scp session —
   > chain it with `&&` so it is still valid when the connection opens, and pass
   > `-i` to force the matching key:
   > ```sh
   > aws ec2-instance-connect send-ssh-public-key --region us-west-2 \
   >   --instance-id <gpu-instance-id> --instance-os-user ubuntu \
   >   --ssh-public-key file://~/.ssh/id_ed25519.pub && \
   > ssh -i ~/.ssh/id_ed25519 -L 8443:localhost:8443 ubuntu@<gpu-eip>
   > ```
   > A `Permission denied (publickey)` almost always means the key expired —
   > re-run the push line and reconnect.
1. Copy the NVIDIA driver / Container Toolkit installer from this repo to the GPU
   host and run it. The host's own clone may lag this file, so copy it from your
   **laptop** with `scp`. Push an ephemeral key and copy in one shell (the
   EC2 Instance Connect key is valid ~60s), using the GPU host's instance id and
   Elastic IP from `gpu-outputs.json`:
   ```sh
   aws ec2-instance-connect send-ssh-public-key --region us-west-2 \
     --instance-id <gpu-instance-id> --instance-os-user ubuntu \
     --ssh-public-key file://~/.ssh/id_ed25519.pub && \
   scp -i ~/.ssh/id_ed25519 exercises/tools/install-gpu.sh ubuntu@<gpu-eip>:~/
   ```
   Then, **over SSH on the GPU host**, run it. It is idempotent and tells you
   whether a reboot is still needed:
   ```sh
   sudo bash ~/install-gpu.sh
   ```
   It installs the newest available headless `-server` driver for the detected
   GPU, adds the Container Toolkit, points Docker at the `nvidia` runtime, and
   verifies the GPU. **Expect it to take a few minutes** — the driver builds a
   DKMS kernel module (you will see `Building ... DKMS` / `Secure Boot not
   enabled`; that is normal, not a hang) — and to **require one reboot** before
   the module loads.
1. When it says the kernel module is not loaded yet, reboot once, then re-run to
   verify. The reboot drops your ephemeral key, so re-push it from the laptop
   before reconnecting (see the ephemeral-key note above):
   ```sh
   sudo reboot
   # from the laptop: re-push the key, then SSH back in (the && chain above),
   # then on the host:
   sudo bash ~/install-gpu.sh
   ```
1. Confirm the GPU is live before continuing, then run the
   [shared preflight](readme.md#mxl-stack-exercises-610):
   ```sh
   nvidia-smi                                   # lists the GPU
   docker run --rm --gpus all ubuntu nvidia-smi # the container runtime sees it too
   ```

## Steps

1. Bring the stack up with the **GPU overlay** and the **flowxer** profile (the
   overlay also lets the monitor, multiviewer and others use NVENC):
   ```sh
   cd ~/mxl-stack/compose/single-host
   docker compose -f compose.yaml -f compose.gpu.yaml --profile flowxer up -d
   docker compose ps flowxer flowxer-gui
   ```
1. Make sure the test player is producing on **both** outputs (Outputs tab at
   <http://localhost:8130> → assign a pattern to Output 1 and Output 2).
1. **On the DCV desktop**, open the FlowXer console at <http://localhost:9620>.
   On first run set the layout: **Settings → Console layout…**, choose format
   `1080p50`, 2 live inputs and 1 ME, and apply. (On this private host no API
   token is needed; see the security note below.)
1. Route cameras into FlowXer's live inputs. In the crosspoint
   (<http://localhost:8099>), connect:
   - **Test player** output 1 *video* + *audio* → **FlowXer** live input 1
   - **Test player** output 2 *video* + *audio* → **FlowXer** live input 2
1. Mix in the console:
   - **Left-click** a source tile to put it on **Preview (PVW)**, **right-click**
     to put it on **Program (PGM)**.
   - Take air with **File → on-air**, then try a **cut** and an **auto** transition
     (mix/wipe) and drag the **T-bar**.
   - Turn on an **upstream keyer** or drop a source into a **DME box** (drag its
     handles on the Program picture) to see the layering.
1. Send the program out. FlowXer's **ME 1 PGM Video** is an MXL sender — in the
   crosspoint route it to a **Multiviewer** input (or **WebRTC monitor** channel 1)
   and watch the mixed program alongside its sources.
1. Tear down when finished. Stop the stack on the host, then **destroy the GPU
   host** so you stop paying for the GPU instance (the base host is untouched):
   ```sh
   docker compose -f compose.yaml -f compose.gpu.yaml --profile flowxer down
   # from your laptop — removes only the second host:
   uv run cdk destroy AwsMxlHandsOnGpu -c gpu=true
   ```

## Extra information

- **Everything is an API call.** The console is a thin client over FlowXer's HTTP
  API — `POST /mixer/cut`, `/mixer/take`, `PATCH /keyers/{id}`, etc. Swagger is at
  <http://localhost:9620/docs>. There is no GUI-only path, which is why it scripts
  and automates cleanly.
- **NVENC sessions.** FlowXer opens `1 + (number of MEs)` NVENC sessions for its
  preview/program streams. The A10G/T4 here are unlimited; a consumer GeForce card
  would cap you after a few and fall back to mosaic tiles.
- **DCV and the GPU coexist.** The DCV *virtual* session renders the desktop on the
  CPU, so the GPU is free for FlowXer's engine — you do **not** need to switch DCV
  to a console session just to mix.
- **Security — set the token on shared networks.** `FLOWXER_API_TOKEN` is empty in
  `.env` because this host is reachable only over SSH/DCV. Before exposing the
  stack anywhere shared, set `FLOWXER_API_TOKEN` (8-128 chars of `A-Za-z0-9._~-`)
  in `~/mxl-stack/compose/single-host/.env` and recreate: calls to the mixer API
  (port 9610) then require a bearer token, while the GUI on 9620 injects it. The
  FlowXer docs are blunt: do not put an unauthenticated mixer on a public address.

[Back to the exercise index](readme.md)

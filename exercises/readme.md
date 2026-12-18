# MXL hands-on exercises (AWS EC2 + DCV)

These are the [CBC MXL hands-on](https://github.com/cbcrc/mxl-hands-on) exercises
adapted to the single-instance AWS host provisioned by this repo. The learning
content is unchanged; the setup steps are rewritten for our environment:

- The host is already bootstrapped: Docker, the `/Volumes/mxl` tmpfs domain, the
  XFCE desktop, Firefox, DCV, `jq`, and the pre-pulled exercise images are all in
  place. There is **no repo clone, no RAM-disk creation, and no image pull** step.
- The hands-on repo lives at `~/mxl-hands-on`; all compose files are under
  `~/mxl-hands-on/docker/exercise-*`.
- Run every command from an **SSH session** (`aws ec2-instance-connect ssh …`).
  Exercises 1 and 2 are entirely CLI. Exercises 3 and 4 produce WebRTC video that
  you watch in **Firefox on the DCV desktop** at `http://localhost:9601` (etc.) —
  the browser is on the instance, so the media never leaves it.

Exercises 1-5 are a faithful port of the CBC originals. Exercises 6-11 are new and
built on the [mxl-stack](https://github.com/LeeO86/mxl-stack) single-host stack
(pre-provisioned at `~/mxl-stack`) — the production-style functions, the NMOS
registry and crosspoint, and IS-05 routing. See [mxl-stack exercises](#mxl-stack-exercises-610)
below for their shared preflight. Exercise 12 is a standalone CBC tool
([mxl-api-bench](https://github.com/cbcrc/mxl-api-bench), pre-provisioned at
`~/mxl-api-bench`) for probing the SDK's C ABI directly.

## Preflight (run once per SSH session)

```sh
# Docker usable without sudo? (a fresh SSH login already has the docker group)
docker ps

# The MXL domain tmpfs and its per-exercise sub-domains must exist. tmpfs is
# wiped on reboot, so recreate the sub-domains if they are missing:
findmnt /Volumes/mxl || sudo mount /Volumes/mxl
sudo mkdir -p /Volumes/mxl/domain_1 /Volumes/mxl/domain_2
sudo chown 1000:1000 /Volumes/mxl/domain_1 /Volumes/mxl/domain_2
```

Run one exercise at a time and `docker compose down` between them — they share the
same domain, so leftovers from a previous exercise can confuse the next.

## Exercises

| # | Title | Access |
|---|-------|--------|
| [1](exercise-1.md) | Single writer and single domain | SSH only |
| [2](exercise-2.md) | Multiple writers and multiple domains | SSH only |
| [3](exercise-3.md) | Watch MXL flows in your browser with a WebRTC player | SSH + DCV browser |
| [4](exercise-4.md) | A DMF ecosystem of GStreamer MXL applications | SSH + DCV browser |
| [5](exercise-5.md) | Explore the domain and grains with the SDK probe tools | SSH only |
| [6](exercise-6.md) | Stand up the mxl-stack core and tour the NMOS node model | SSH + DCV browser |
| [7](exercise-7.md) | Route an MXL flow two ways: the crosspoint and raw IS-05 | SSH + DCV browser |
| [8](exercise-8.md) | SRT contribution: an external feed into MXL and back | SSH + DCV browser |
| [9](exercise-9.md) | Mix audio and read levels on the scopes | SSH + DCV browser |
| [10](exercise-10.md) | Vision mixing with FlowXer (GPU host) | SSH + DCV browser |
| [11](exercise-11.md) | SRT contribution through AWS Elemental MediaConnect | SSH + DCV browser + cloud |
| [12](exercise-12.md) | Probe the MXL C ABI with mxl-api-bench | SSH + DCV browser |

Exercise 5 uses a **tools image** (`mxl-tools:latest`) because the CBC images ship
only `mxl-info`. On a fresh deploy the host bootstrap **builds it automatically in
the background** (pinned SDK commit; ~15-20 min; log at `/var/log/mxl-tools-build.log`),
so there's nothing to build by hand — just confirm it finished. The manual build
(`tools/build-tools-image.sh` or the steps in the exercise) is only for an older
host or a deliberate rebuild.

## mxl-stack exercises (6-10)

These use the [mxl-stack](https://github.com/LeeO86/mxl-stack) single-host stack,
**not** the CBC `~/mxl-hands-on` repo. The host bootstrap already cloned it to
`~/mxl-stack`, wrote `compose/single-host/.env` with this host's private IP, and
pulled every image (core, extras, FlowXer). The key shift from exercises 1-5: here
**each function is a full NMOS node and routing is done over IS-05** (in the
crosspoint UI or by hand), not by sharing a hard-coded domain.

**Shared preflight (run once per session):**

```sh
# The MXL tmpfs must be mounted (it is wiped on reboot). The mxl-stack functions
# create their own sub-domains (player/, multiviewer/, ...) under it as uid 1000.
findmnt /Volumes/mxl || sudo mount /Volumes/mxl

# A disciplined TAI clock is required (grains are indexed off CLOCK_TAI). The
# bootstrap set chrony with leapsectz; confirm the kernel TAI offset reads 37:
adjtimex --print | grep -i 'tai'

# Work from the single-host stack directory; confirm HOST_IP is a real IPv4:
cd ~/mxl-stack/compose/single-host && grep HOST_IP .env
```

Run the mxl-stack exercises on their **own** — bring the CBC exercises down first
(`docker compose down` in any `~/mxl-hands-on/docker/exercise-*`), since the
functions scan all of `/Volumes/mxl` and a leftover CBC domain only adds noise.
Every mxl-stack web UI is reached from **Firefox on the DCV desktop** at
`http://localhost:<port>` (the services use host networking, so loopback works
on-host and no media port is ever exposed to the internet).

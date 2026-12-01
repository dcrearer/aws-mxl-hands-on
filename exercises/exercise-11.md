# Exercise 11 — SRT contribution through AWS Elemental MediaConnect

## Synopsis

Exercise 8 pushed SRT **straight** into the host's `mxl-srt-gateway`. In the real
world you rarely let a contributor dial your production host directly — you put a
managed transport tier in front of it. **AWS Elemental MediaConnect** is that tier:
a cloud SRT **router** that terminates the contribution feed, encrypts it, applies
source failover, and fans it out to one or more outputs. Here the contributor pushes
to a MediaConnect flow, and the host gateway **pulls** from the flow and decodes it
into MXL — the gateway's role flips from *listener* (ex 8) to *caller*.

```
FFmpeg (SRT caller) ──SRT──► MediaConnect flow ──SRT output──► srt-gateway ──-► MXL video+audio
 contributor               (srt-listener source)  (srt-listener)  (caller)       │ IS-05
                            AES-256, allow-list                                  │
                                                          webrtc-monitor ◄───────┘ ─► browser
```

This exercise provisions a **new, opt-in CDK stack** (`AwsMxlHandsOnMediaConnect`).
MediaConnect is **billed per flow-hour plus data** and has no free tier, so it is
not part of the base `--all` deploy — you add it just for this lab and tear it down
after.

## Prerequisites — deploy the MediaConnect stack

Unlike exercises 1-10, this one needs a cloud resource beyond the host. Deploy the
MediaConnect stack from your laptop (not the host). The flow's SRT output is locked
to the host's **Elastic IP**, so the host must already be deployed.

1. Deploy the MediaConnect stack alongside the host. `contributor_cidr` is the
   public `/32` that is allowed to push the contribution feed — set it to the host's
   own public IP if you will simulate the contributor from a second SSH session on
   the host (as below), or to your laptop's IP if you will push from there:
   ```sh
   uv run cdk deploy AwsMxlHandsOnMediaConnect \
     -c ip=$(curl -s https://checkip.amazonaws.com)/32 \
     -c mediaconnect=true \
     -c contributor_cidr=<contributor-ip>/32
   ```
1. Note the stack outputs — you will paste these into FFmpeg and the gateway:
   - `SourceIngestUrl` — the `srt://<ingest-ip>:<port>` the **contributor** pushes to.
   - `OutputDescribeCmd` — a one-liner that prints the flow's **output listener IP**
     (CloudFormation does not surface it), which the **gateway** dials.
   - `PassphraseCmd` — fetches the generated SRT passphrase from Secrets Manager.
1. Start the flow if it is not already active, and read the output listener address:
   ```sh
   aws mediaconnect start-flow --flow-arn <flow-arn>          # outputs include StartFlowCmd
   # then run the OutputDescribeCmd from the stack outputs:
   aws mediaconnect describe-flow --flow-arn <flow-arn> \
     --query 'Flow.Outputs[0].{Ip:ListenerAddress,Port:Port}' --output table
   ```

Then run the [shared preflight](readme.md#mxl-stack-exercises-610); the core stack
should be up from exercises 6/7, and the **extras** profile (the SRT gateway) from
exercise 8:

```sh
cd ~/mxl-stack/compose/single-host
docker compose --profile extras up -d
docker compose ps srt-gateway
```

## Where things live (ports and consoles)

Two tiers to keep straight:

- **The SRT router is MediaConnect, and it lives in AWS — not on localhost.** You
  observe it in the **AWS Console** (MediaConnect → Flows → `mxl-srt-contribution`)
  or via the CLI (`describe-flow`, the `*Cmd` stack outputs). There is no
  `localhost` port for MediaConnect.
- **Everything else runs on the host** and is reached from **Firefox on the DCV
  desktop** at `http://localhost:<port>` (host networking, so loopback works on-host
  and nothing is exposed to the internet).

| What | Where | Role in this exercise |
|------|-------|-----------------------|
| **AWS Elemental MediaConnect** | AWS Console / CLI (no localhost) | The SRT router: source `:2000`, output `:2001` |
| **SRT gateway UI** | <http://localhost:8120> | Create the ingest channel that pulls MediaConnect's output into MXL |
| **NMOS crosspoint** (login `admin` / `admin`) | <http://localhost:8099> | IS-05 routing — wire the gateway's MXL senders to the monitor |
| **WebRTC monitor** | <http://localhost:8100> | Watch/listen to the contributed feed in the browser |
| **Multiviewer** | <http://localhost:8110> | Optional: view the feed as a multiviewer input |
| **Scopes** | <http://localhost:8170> | Optional: waveform/vectorscope on the feed |
| **Audio mixer** | <http://localhost:8190> | Optional: mix the contributed audio (see exercise 9) |
| **Test player** | <http://localhost:8130> | Optional: a second local source to route alongside |
| **FlowXer console** | <http://localhost:9620> (API `9610`, Swagger `9620/docs`) | Optional (GPU host): mix the feed as a live input (exercise 10) |
| **NMOS registry query API** | <http://localhost:3211/x-nmos/query/v1.3/> | Inspect nodes/senders/receivers (see exercise 6) |

The MediaConnect SRT ports (`2000` source, `2001` output) are **not** localhost —
they are reached at the flow's public ingest/listener IPs (the `SourceIngestUrl` and
`OutputDescribeCmd` stack outputs).

## Steps

1. Fetch the SRT passphrase so both ends share it (MediaConnect generated it):
   ```sh
   aws secretsmanager get-secret-value --region <region> \
     --secret-id <srt-passphrase-arn> --query SecretString --output text
   ```
1. **On the DCV desktop**, open the SRT gateway UI at <http://localhost:8120>. On the
   **Channels** tab, create an **ingest** channel that **pulls from MediaConnect** —
   the gateway is the *caller* this time:
   - Direction: **ingest** (SRT → MXL)
   - SRT mode: **caller** (the gateway dials MediaConnect, which is listening)
   - Remote host / port: the **output listener IP and port** from the `describe-flow`
     above
   - Passphrase: the value from step 1; key length **AES-256**
   - Target raster/format: match the stack (`1080p50`)

   **Apply** the draft. The channel stays "connecting" until a feed is flowing —
   that is next.
1. Make sure the flow is running — it is created in `STANDBY` and bills (and
   accepts SRT) only once started:
   ```sh
   # the StartFlowCmd from the stack outputs
   aws mediaconnect start-flow --region <region> --flow-arn <flow-arn>
   ```
1. Simulate the remote contributor. Push a test picture and tone to the
   **MediaConnect source** — the `SourceIngestUrl` stack output. MediaConnect is the
   listener; FFmpeg is the caller. Because the flow's source is allow-listed to your
   laptop's IP (`contributor_cidr`, which defaults to your `ip`), **run FFmpeg on
   your laptop**, not on the host:
   ```sh
   PASS=$(aws secretsmanager get-secret-value --region <region> \
     --secret-id <srt-passphrase-arn> --query SecretString --output text)

   ffmpeg -re -f lavfi -i testsrc2=size=1920x1080:rate=50 \
          -f lavfi -i sine=frequency=1000:sample_rate=48000 \
     -c:v libx264 -preset veryfast -tune zerolatency -pix_fmt yuv420p \
     -c:a aac -ar 48000 -f mpegts -t 120 \
     "srt://<source-ingest-ip>:2000?mode=caller&latency=200000&passphrase=$PASS&pbkeylen=32"
   ```
   - No **stream-id** is needed — this flow sets no stream-id allow-list (unlike the
     direct gateway listener in exercise 8).
   - FFmpeg's `latency` is in **microseconds** (hence `200000` = 200 ms); libsrt and
     MediaConnect use milliseconds. SRT negotiates the larger of the two sides, so
     MediaConnect's 200 ms wins regardless — this just makes it explicit.
   - `pbkeylen=32` = AES-256, matching the 32-char generated passphrase. If the
     handshake never connects, it is almost always a passphrase/key-length or
     allow-list mismatch — SRT fails silently on both.
   - No local FFmpeg? Any build with SRT works (`brew install ffmpeg`, or
     `docker run --rm linuxserver/ffmpeg …` on the laptop — drop `--network host`,
     which is Linux-only).

   **Variant — stream your real webcam (macOS).** Instead of bars and tone, push
   your Mac's FaceTime camera and microphone with FFmpeg's `avfoundation` capture.
   First list the devices and note the indices (`video:audio`):
   ```sh
   ffmpeg -f avfoundation -list_devices true -i ""
   # e.g. video [0] FaceTime HD Camera   audio [0] MacBook Air Microphone  ->  "0:0"
   ```
   Then capture and send (runs until Ctrl-C — no `-t`, and no `-re`, since a camera
   is already real-time):
   ```sh
   ffmpeg -nostdin -f avfoundation -framerate 30 -video_size 1280x720 -i "0:0" \
     -c:v libx264 -preset veryfast -tune zerolatency -pix_fmt yuv420p -g 60 \
     -c:a aac -ar 48000 -b:a 128k -f mpegts \
     "srt://<source-ingest-ip>:2000?mode=caller&latency=200000&passphrase=$PASS&pbkeylen=32"
   ```
   - **Permissions:** macOS prompts for **Camera** and **Microphone** access for your
     terminal on first run (System Settings → Privacy & Security). Deny either and
     FFmpeg errors or sends silent.
   - **Audio is the `:0` after the colon** — the MacBook mic. Use `-i "0:1"` if your
     mic is a different index; `-i "0"` (no colon) would send video only.
   - The input `pix_fmt yuv420p` warning is harmless: the camera delivers `uyvy422`
     and FFmpeg converts it for the x264 output.
   - **One caller at a time.** The MediaConnect SRT source accepts a single
     connection, so stop any other push first (`pkill -f avfoundation`, wait ~5 s for
     the source to release) or the new one is rejected with an "application-defined
     rejection".
1. Watch it light up in **three** places — this is the point of the lab:
   - **MediaConnect console / CLI**: `aws mediaconnect describe-flow --flow-arn <arn>`
     shows the source `Connected` with rising bitrate. MediaConnect has terminated
     the contribution.
   - **Gateway UI Dashboard** (8120): the ingest channel now shows a picture, rising
     SRT stats and audio meters — the gateway pulled the flow and is writing MXL.
   - The feed has crossed **two SRT hops** (contributor→MediaConnect, MediaConnect→
     gateway), both AES-256 encrypted.
1. Route the gateway's ingest output to the monitor, exactly as in exercise 8. In the
   crosspoint (<http://localhost:8099>), connect the **SRT gateway** ingest *video*
   and *audio* senders → **WebRTC monitor** channel 2.
1. Open the monitor (<http://localhost:8100>), unmute channel 2, and watch the
   contributed feed arrive via MediaConnect, decoded through MXL, out over WebRTC.
1. **Tear down the cloud cost** when finished — stop or delete the flow so you are not
   billed per hour:
   ```sh
   aws mediaconnect stop-flow --flow-arn <flow-arn>
   # or remove the stack entirely:
   uv run cdk destroy AwsMxlHandsOnMediaConnect -c mediaconnect=true
   ```

## Extra information

### Why MediaConnect instead of a direct SRT dial (ex 8)

- **It is a router, not just a pipe.** One flow can fan the same contribution out to
  several outputs (your MXL host, a backup host, an archive), add **source failover**
  across two inbound SRT streams, and enforce an **AES passphrase + CIDR allow-list**
  at the edge — before the feed ever reaches your production host.
- **The host stops being internet-facing for media.** The gateway only ever *dials
  out* (caller), so no inbound UDP rule on the host security group — MediaConnect
  absorbs the listener role and the attack surface.

### Why the gateway is the caller here

The side with the stable, reachable address should listen; the caller dials it.
MediaConnect is the stable managed endpoint, so it listens on both the source and the
output, and both the contributor and the gateway are callers. The gateway's egress is
plain outbound UDP, covered by the host's existing `allow_all_outbound` — nothing new
to open. (Contrast ex 8, where the gateway listened because FFmpeg on the same host
dialed it.)

### The return path (MXL → SRT → MediaConnect), optional

Deploy the stack with `-c mediaconnect_return=true` to add a second flow whose source
is an SRT **listener** waiting for the host. Then create a second gateway channel —
direction **egress**, mode **caller** — pointed at that flow's ingest address, pick an
MXL source (a multiviewer or the FlowXer program from ex 10), and MediaConnect will
distribute the finished program onward. This is the full cloud-production round trip:
contribution in through MediaConnect, mixed in MXL, program back out through
MediaConnect.

### Public SRT vs a VPC interface

This lab uses **public SRT endpoints** with an Elastic IP in the allow-list — simplest,
and it matches the host's public-subnet/no-NAT design. The media crosses the public
internet but is AES-256 encrypted end to end. For a production deployment you would
instead attach a **MediaConnect VPC interface** (`CfnFlowVpcInterface`) so the
MediaConnect↔host hop stays inside the VPC and never touches the public internet.

### Encryption

SRT encryption here is **AES-256 with a static key** (the passphrase) stored in
Secrets Manager; MediaConnect reads it through a role it assumes, and the same
passphrase is set on the contributor and the gateway. Both SRT ends must agree on
passphrase **and** key length (`pbkeylen=32` for AES-256), or the handshake fails
silently — the channel just never connects.

[Back to the exercise index](readme.md)

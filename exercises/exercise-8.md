# Exercise 8 — SRT contribution: an external feed into MXL and back

## Synopsis

On AWS you cannot bring SMPTE ST 2110 in (no E810 NIC, no multicast), so **SRT is
the contribution path**: a compressed MPEG-TS stream over UDP, decoded to
uncompressed MXL on arrival. The `mxl-srt-gateway` does both directions. Here you
ingest an external SRT feed (simulated with FFmpeg) into MXL and view it, then see
how egress sends MXL back out as SRT.

```
FFmpeg (SRT caller)  ──MPEG-TS/SRT──►  srt-gateway (listener)  ──► MXL video+audio
                                                                     │ IS-05
                                              webrtc-monitor ◄───────┘ ─► browser
```

Run the [shared preflight](readme.md#mxl-stack-exercises-610). The core stack
should be up from exercise 6/7.

## Steps

1. Add the **extras** profile, which includes the SRT gateway (and colour
   corrector), to the running stack:
   ```sh
   cd ~/mxl-stack/compose/single-host
   docker compose --profile extras up -d
   docker compose ps srt-gateway
   ```
1. **On the DCV desktop**, open the SRT gateway UI at <http://localhost:8120>.
   On the **Channels** tab, create a new channel:
   - Direction: **ingest** (SRT → MXL)
   - SRT mode: **listener** (the gateway waits; FFmpeg will dial in)
   - Target raster/format: match the stack (`1080p50`)

   **Apply** the draft. The channel now shows a `peer_url` — the `srt://…` line a
   contributor puts into their encoder. Copy it (Dashboard or the channel's
   details; or `GET /api/v1/channels/<id>/peer-url`).
1. Simulate a remote contributor pushing a feed. In a **second SSH session**, run
   FFmpeg as an SRT **caller** to that `peer_url`, generating a test picture and
   tone (bounded to 60 s; drop `-t 60` to run until Ctrl-C). Paste the `peer_url`
   you copied as the output:
   ```sh
   docker run --rm --network host linuxserver/ffmpeg \
     -re -f lavfi -i testsrc2=size=1920x1080:rate=50 \
         -f lavfi -i sine=frequency=1000:sample_rate=48000 \
     -c:v libx264 -preset veryfast -tune zerolatency -pix_fmt yuv420p \
     -c:a aac -ar 48000 -f mpegts -t 60 \
     "<paste-the-peer_url-here>"
   ```
   Back in the gateway UI Dashboard, the channel should show a picture, rising SRT
   stats, and audio meters — the gateway is decoding the TS and writing MXL.
1. Route the gateway's ingest output to the monitor. In the crosspoint
   (<http://localhost:8099>), connect the **SRT gateway** ingest *video* and
   *audio* senders → **WebRTC monitor** channel 2 *video* and *audio* (the same
   IS-05 operation as exercise 7).
1. Open the monitor (<http://localhost:8100>), unmute channel 2, and watch the
   contributed feed arrive over SRT, decoded through MXL, and out over WebRTC.
1. Stop the FFmpeg push (it ends after 60 s or Ctrl-C). To tear down just the
   extras again, keep the core up and run `docker compose stop srt-gateway`.

## Extra information

### Connection modes (why listener here)

- **Caller** — the gateway dials out; only outbound UDP is needed. On AWS this is
  the usual egress mode (your cloud function calls a remote receiver that listens).
- **Listener** — the far end dials in, as FFmpeg did here. An internet-facing
  listener needs a NAT/security-group rule, a passphrase, and a stream-id
  allow-list; the gateway refuses to start a listener with `exposure=internet`
  without them. On this private host that protection is relaxed.
- **Rendezvous** — both ends bind local ports.

SRT is UDP and will not traverse a corporate HTTP proxy.

### Egress (MXL → SRT), the return path

Create a second channel with direction **egress**, choose an MXL source (e.g. a
multiviewer or FlowXer program), and the gateway encodes it (default libx264
`veryfast`/`zerolatency`, AAC audio) and sends SRT. Its `peer_url` is then the line
*your* downstream player uses — `ffplay "<peer_url>"` on the DCV desktop, or a
remote receiver. This is how a cloud production hands a finished program back out.

### Codecs

`DECODER`/`ENCODER` default to `auto`: the image carries NVDEC/NVENC/CUDA and uses
the GPU when one is present (exercise 10's host), falling back to CPU per stream.
On the CPU host here, ingest decodes and egress encodes on the CPU.

[Back to the exercise index](readme.md)

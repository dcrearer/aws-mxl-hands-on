# Exercise 3 — watch MXL flows in your browser with a WebRTC player

## Synopsis

We add a **WebRTC player** to the environment. `mxl2webrtc` reads MXL flows and
sends them to a browser through MediaMTX (a WebRTC media server), so you can watch
the video and hear the audio produced by MXL writers in real time. This exercise
also uses the GStreamer clip-player, which writes a transport-stream file directly
into an MXL domain.

```
Node / EC2 host
  writer (test source) ─┐
  clip-player ──────────┼─► tmpfs /Volumes/mxl/domain_1 ─┬─► reader
                                                         └─► mxl2webrtc ─► mediamtx ─► browser
```

**Viewing happens in Firefox on the DCV desktop.** Because the browser is on the
instance, the WebRTC signaling (TCP 8889) and media (UDP 8189) stay on loopback —
nothing is exposed to the internet, and no `MTX_WEBRTCADDITIONALHOSTS` tweak is
needed. Do **not** try to view it by SSH-forwarding port 9601: the page would load
but the UDP media can't traverse an SSH tunnel.

## Steps

Run steps 1–5 from an SSH session; do step 6 in the DCV desktop browser.

1. Go to the exercise 3 folder:
   ```sh
   cd ~/mxl-hands-on/docker/exercise-3
   ```
1. Add a `domain_def.json` so the WebRTC player can discover flows in the domain:
   ```sh
   cp ./data/domain_def.json /Volumes/mxl/domain_1/
   ```
1. Look at the compose file; note the `webrtc-player` (mxl2webrtc) and `mediamtx`
   services:
   ```sh
   cat docker-compose.yml
   ```
1. Start the containers:
   ```sh
   docker compose up -d
   ```
1. Confirm everything is running (the first start may still be pulling the
   `mediamtx` image — give it a few seconds):
   ```sh
   docker compose ps
   ```
1. **On the DCV desktop**, open Firefox and go to the WebRTC player. Using what
   you learned in Exercises 1–2, can you view every flow in the domain?

   | App | URL | API docs |
   |-----|-----|----------|
   | MXL to WebRTC | <http://localhost:9601> | <http://localhost:9601/docs> |

1. When you are done, shut down the containers (from SSH):
   ```sh
   docker compose down
   ```

## Extra information

This exercise moves from command-line inspection to visual confirmation of MXL.

The applications:

- `mxl-gst-testsrc` **(writer)** — generates test video and audio. The `-t` text
  overlay stamps a label on the frames; look for `Original Flow` in the compose
  file and in the player.
- `mxl-gst-looping-filesrc` **(clip-player)** — loops a transport-stream file
  (`-i /app/sizzle.ts`) and writes its video and audio into the domain.
- `mxl2webrtc` **(reader/player)** — converts MXL grains (V210 video, audio
  samples) to a WebRTC stream and publishes it to MediaMTX, which serves it to the
  browser.

[Back to the exercise index](readme.md)

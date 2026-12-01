# Exercise 9 — mix audio and read levels on the scopes

## Synopsis

Two measurement-and-production functions. The **audio mixer** takes MXL audio
flows into a routable matrix of channel strips, DSP and buses, and publishes its
buses back as MXL flows. The **scopes** function reads a video flow and renders
waveform/parade scopes you can watch. Both are routed the same IS-05 way.

```
test-player audio ─► audio-mixer (strip → bus) ─► bus flow ─► webrtc-monitor
test-player video ─► scopes (rgb-parade) ─► scopes UI / monitor
```

Run the [shared preflight](readme.md#mxl-stack-exercises-610); the core stack
should be up, with test-player Output 1 producing video **and** audio.

## Part A — audio mixer

1. In the crosspoint (<http://localhost:8099>), connect **Test player** output 1
   *audio* → an **Audio mixer** input receiver (e.g. input 1).
1. Open the mixer at <http://localhost:8190>. On the **Console** tab, the strip
   fed by that input should show signal on its meter. Select the strip, raise its
   fader off `-inf`, and confirm it is unmuted.
1. Send the strip to a bus: on the **Routing** tab, click the cell where the
   strip's row meets a bus column (it goes yellow), then click again within 3 s to
   send at 0 dB. (Or drag strip → bus on the **Graph** tab.)
1. That bus is published as an MXL sender. In the crosspoint, connect the mixer's
   **bus** sender → **WebRTC monitor** channel 1 *audio*, and the test player's
   *video* → channel 1 *video* so you have a picture to go with it.
1. Open the monitor (<http://localhost:8100>), unmute channel 1, and confirm you
   hear the mixed bus. Move the fader in the mixer and hear it change live.
1. **(Optional) metering:** the **Meters** tab shows PPM/true-peak; enable loudness
   on the bus to read momentary/short-term/integrated LUFS (BS.1770-4).

## Part B — scopes

1. In the crosspoint, connect **Test player** output 1 *video* → the **Scopes**
   input receiver.
1. Open the scopes at <http://localhost:8170>. With the default `rgb-parade` mode
   you see the RGB parade of the test pattern; the colour bars give a textbook
   parade (equal steps, full range). Try other modes in the UI.
1. The scope rendering is itself an MXL flow. Route the **Scopes** sender →
   **WebRTC monitor** channel 2 *video* to prove it is a first-class flow you can
   send anywhere, then view it in the monitor beside the source.

## Steps to finish

1. Disconnect the routes in the crosspoint, or `docker compose down` to stop the
   stack (each function removes its own sub-domain on shutdown).

## Extra information

- **The mixer is real-time.** The compose file gives it `SYS_NICE` and
  `MIXER_RT_PRIORITY=49` so its DSP thread runs `SCHED_FIFO`. For production it
  wants an even number of whole cores under the static CPU manager; on this shared
  CPU host the defaults are fine for a light mix. Watch
  `mxl_audio_mixer_dsp_deadline_misses_total` in `/metrics` if audio glitches.
- **Processing.** The **Processing** tab is a drag-and-drop chain — EQ, compressor,
  limiter, gate, de-esser, ducker, leveler, up to 32 nodes. The fader tile marks
  the pre/post boundary.
- **Flow ids are stable.** Mixer bus/output flow ids are a UUIDv5 of `NMOS_SEED`
  plus the signal id, so a route survives a restart — unlike the position-derived
  ids of the test player.
- **Scopes and SIMD.** Scopes render on the CPU with AVX2/AVX-512 (or CUDA on a
  GPU host); `SCOPES_MODE` picks waveform vs parade vs vectorscope.

[Back to the exercise index](readme.md)

# Exercise 4 — a DMF ecosystem of GStreamer MXL applications

## Synopsis

Build a full stream-augmentation workflow with web applications that produce,
switch, key, and play MXL flows. The apps use the MXL SDK (including its Rust
bindings and GStreamer plugins) and ship as pre-built images — nothing to compile.

```
Sources                      Processing                 Output
  HLS2MXL -------─┐             Input Selector ─► HTML5 Keyer─┐
  File Player ---─┼─----------► Input Selector                ├─► MXL2WebRTC ─► browser
  Test Generator ─┘             Audio Mix ──-────────────-────┘
  WebRTC2MXL ─────────────────► Audio Mix
```

Drive the stack from SSH; use the web UIs in **Firefox on the DCV desktop** (same
loopback reasoning as Exercise 3 — the browser is on the instance).

## Steps

1. Go to the exercise 4 folder:
   ```sh
   cd ~/mxl-hands-on/docker/exercise-4
   ```
1. Start the system. `start.sh` creates `domain_1`, installs the demo clip and the
   SPX graphics assets, then runs `docker compose up -d`:
   ```sh
   ./start.sh
   ```
   You can add your own `.mp4`/`.ts` clips to `./data/Clips` for the file player.
1. **On the DCV desktop**, open Firefox and work through the applications to
   reproduce the workflow above. More usage detail is in
   `~/mxl-hands-on/gst-apps/README.md`.

   | App | URL | API docs |
   |-----|-----|----------|
   | Test Generator | <http://localhost:9600> | <http://localhost:9600/docs> |
   | MXL Info GUI | <http://localhost:9699> | <http://localhost:9699/docs> |
   | MXL to WebRTC | <http://localhost:9601> | <http://localhost:9601/docs> |
   | File Player | <http://localhost:9602> | <http://localhost:9602/docs> |
   | HLS to MXL Gateway | <http://localhost:9603> | <http://localhost:9603/docs> |
   | Input Selector | <http://localhost:9604> | <http://localhost:9604/docs> |
   | HTML5 Keyer | <http://localhost:9605> | <http://localhost:9605/docs> |
   | WebRTC to MXL | <http://localhost:9606> | <http://localhost:9606/docs> |
   | SPX server | <http://localhost:5660> | none |

   Reference 1920×1080p60 HLS streams for the HLS2MXL gateway:
   ```text
   https://devstreaming-cdn.apple.com/videos/streaming/examples/img_bipbop_adv_example_fmp4/master.m3u8
   https://test-streams.mux.dev/x36xhzz/x36xhzz.m3u8
   ```
1. When you are done, shut down the containers:
   ```sh
   ./stop.sh
   ```

## Notes

- This is where our setup's **available tools** will be expanded — additional
  sources, processing blocks, and MXL utilities layered onto this ecosystem.
- The HTML5 Keyer uses a Chromium-based renderer and needs extra shared memory;
  the compose file already sets `shm_size: 1gb` for it.
- Full open-source component and license breakdown is in the upstream
  [Exercise 4](https://github.com/cbcrc/mxl-hands-on/blob/main/Exercises/Exercise4.md)
  and `~/mxl-hands-on/gst-apps/README.md`.

[Back to the exercise index](readme.md)

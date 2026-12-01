# Exercise 5 — explore the domain and grains with the SDK probe tools

## Synopsis

The CBC exercise images bundle only `mxl-info`. The MXL SDK ships more tools for
looking at flows and grains in depth:

- **`mxl-video-probe`** — opens a video-flow reader and verifies grains, reporting
  delivery **rate, latency (min/mean/max) and jitter**, and (with a reference
  file) payload-byte and frame-order integrity.
- **`mxl-data-probe`** — for **Data (ANC/metadata) flows**: reads grains from the
  head and prints their **RFC-8331 ANC elements**.
- **`mxl-gst-sink`** — reads a flow out of the domain and renders it in a
  GStreamer window (`autovideosink`), i.e. a native preview without WebRTC.
- **`mxl-info`** — the flow/domain inspector from Exercise 1 (recap here).

These build by default in the SDK (only the Fabric tools need a special flag), so
we produce a small "tools" image once and run the tools against a live flow.

Most steps are CLI over SSH; the `mxl-gst-sink` preview opens a window, so that
one step runs on the **DCV desktop**.

## The tools image (built automatically on fresh deploys)

You do **not** build this by hand on a freshly deployed host. The bootstrap builds
`mxl-tools:latest` in the background (pinned to a specific SDK commit), logging to
`/var/log/mxl-tools-build.log`. It takes ~15-20 min and does not block boot or
exercises 1-4, so just confirm it finished before starting this exercise:

```sh
docker image inspect mxl-tools:latest >/dev/null 2>&1 && echo ready || tail -f /var/log/mxl-tools-build.log
```

If you need to (re)build it by hand — a host that predates this bootstrap, or to
use a different SDK ref — build it as below. It reuses the SDK's own example
image (the `mxl` stage of `examples/Dockerfile`), which installs the full tool set.

Build from the SDK's `main` branch, **not** the `dmf-mxl` submodule: that
submodule is pinned to v1.1.0, and `mxl-video-probe` was added to the SDK *after*
v1.1.0 (it is not on `release/v1.1` or any tag). `mxl-data-probe` and `mxl-info`
exist in v1.1.0, but `mxl-video-probe` needs `main`.

```sh
# pinned to the same commit the host bootstrap uses, for a matching rebuild
git clone https://github.com/dmf-mxl/mxl.git /tmp/mxl-src
git -C /tmp/mxl-src checkout 6e654e2e2741c6adaece1a26b0a4c46cebacd319
docker build --target mxl -t mxl-tools:latest -f /tmp/mxl-src/examples/Dockerfile /tmp/mxl-src
```

(Or run `exercises/tools/build-tools-image.sh` from this repo if it is on the
host.) First build pulls vcpkg dependencies and takes ~15-20 minutes; it is
cached afterwards. Confirm the probes are present — the list must include
`mxl-video-probe`:

```sh
docker run --rm mxl-tools:latest sh -c 'ls /usr/bin/mxl-*'
```

> Reading a v1.1.0-produced flow with a `main`-built probe is fine — the Flow API
> and on-disk layout are stable across the v1.1 line. If you only need
> `mxl-data-probe`, a v1.1.0 build is enough.

## Steps

1. Start a flow to probe. Either exercise works; exercise 1 is simplest:
   ```sh
   cd ~/mxl-hands-on/docker/exercise-1 && docker compose up -d
   ```
1. List the flows and copy a **video** flow id:
   ```sh
   docker run --rm -v /Volumes/mxl/domain_1:/domain:ro mxl-tools:latest \
     mxl-info -d /domain -l
   FLOW1V_ID=5fbec3b1-1b0f-417d-9059-8b94a47197ed
   ```
1. Verify 300 video grains and read the rate/latency/jitter report. The probe
   checks the grain index, the invalid-grain flag, and that measured elapsed time
   is within 1% of the expected duration; it also prints
   `latency_min/mean/max_ms` and `jitter_ms`:
   ```sh
   docker run --rm -v /Volumes/mxl/domain_1:/domain:ro mxl-tools:latest \
     mxl-video-probe -d /domain -f $FLOW1V_ID --count 300
   ```
   Let it run (300 grains ≈ 10 s at ~30 fps). A read error, a grain-index
   mismatch, or timing outside tolerance makes it exit non-zero.
1. Raise `--count` to watch jitter over a longer window, or lower the per-grain
   timeout to see how it reports a stall:
   ```sh
   docker run --rm -v /Volumes/mxl/domain_1:/domain:ro mxl-tools:latest \
     mxl-video-probe -d /domain -f $FLOW1V_ID --count 1800 --timeout-ms 500
   ```
1. **Preview the flow natively with `mxl-gst-sink` (on the DCV desktop).** Unlike
   the probes, this opens a GStreamer window (`autovideosink`), so run it from a
   terminal **on the DCV desktop**, not a plain SSH session, and give the
   container access to the desktop's X display. Set `FLOW1V_ID` again here — this
   is a different shell from your SSH session:
   ```sh
   FLOW1V_ID=5fbec3b1-1b0f-417d-9059-8b94a47197ed
   echo "$DISPLAY"        # note the desktop's display (e.g. :0)
   xhost +local:          # let the local container talk to the X server
   docker run --rm \
     -e DISPLAY="$DISPLAY" \
     -v /tmp/.X11-unix:/tmp/.X11-unix \
     -v /Volumes/mxl/domain_1:/domain:ro \
     mxl-tools:latest \
     mxl-gst-sink -d /domain -v $FLOW1V_ID
   ```
   A window shows the live flow; `Ctrl-C` to stop, then `xhost -local:` to revoke
   access. Pass `-v` more than once (`-v <id1> -v <id2>`) for a multiviewer. Skip
   `-a` (audio): `autoaudiosink` needs a sound device, which this headless host
   does not have.

   > The X-into-container wiring (the `DISPLAY` value and `xhost`) is the part to
   > adjust if the window does not appear — confirm `echo $DISPLAY` inside the DCV
   > desktop and that `/tmp/.X11-unix` exists. `autovideosink` falls back to
   > `ximagesink`, which the image's GStreamer plugins provide.

1. **Data flows (ANC).** `mxl-data-probe` reads a Data/ANC flow and prints its
   RFC-8331 elements. Neither the exercise-1 test source nor the CBC apps produce
   one, but the `mxl-tools` image has what you need to make one: the `mxl`
   GStreamer plugin (`mxlsink`) plus the `rsclosedcaption` elements (`tttocea608`,
   `cctost2038anc`). So you generate a `video/smpte291` ANC flow carrying CEA-608
   closed captions, then probe it.

   Write the ANC flow (domain mounted **read-write**, since we write) — an SRT
   caption file → CEA-608 → ST 2038 ANC → `mxlsink`. On a turnkey host the tools
   image already includes the `libmxl` symlink fix, so `mxlsink` runs directly:
   ```sh
   DATA_FLOW_ID=2fbec3b1-1b0f-417d-9059-8b94a47197ef
   printf '1\n00:00:00,000 --> 00:10:00,000\nMXL ANC data flow demo\n' > /tmp/caps.srt
   docker run --rm \
     -v /Volumes/mxl/domain_1:/domain -v /tmp/caps.srt:/caps.srt:ro \
     mxl-tools:latest gst-launch-1.0 -e \
     filesrc location=/caps.srt ! subparse ! tttocea608 mode=pop-on ! ccconverter ! \
     closedcaption/x-cea-608,framerate=30000/1001 ! cctost2038anc ! \
     meta/x-st-2038,alignment=frame,framerate=30000/1001 ! \
     mxlsink flow-id=$DATA_FLOW_ID domain=/domain
   ```
   Then read a few entries (the ring retains the cue, so the writer need not still
   be running):
   ```sh
   docker run --rm -v /Volumes/mxl/domain_1:/domain:ro mxl-tools:latest \
     mxl-data-probe -d /domain -f $DATA_FLOW_ID --count 1
   ```
   `--count` counts individual stored entries including fragments (shown
   separately, not reassembled); raise it to read more.

   Expected — the probe decodes the RFC-8331 ANC and identifies the CEA-608 packet:
   ```text
   Grain 53749041063
     RFC-8331 length: 16 bytes
     ANC count: 1
     ANC element 0
       line: 9
       DID/SDID: 0x61/0x02 - SMPTE ST 334 CEA-608 closed captions
       DC: 3
       UDW: 0x80 0x80 0x80
   ```

1. Tear down the flow:
   ```sh
   cd ~/mxl-hands-on/docker/exercise-1 && docker compose down
   ```

## Notes

- The domain is mounted **read-only** (`:ro`) — the probes only read. They cannot
  update the flow's `lastReadTime` through a read-only mount, which is harmless
  for inspection. Drop `:ro` if you want the access time to update.
- `mxl-video-probe`'s reference-file mode (`--reference`) checks payload bytes and
  frame order, but the stock `mxl-gst-testsrc` adds a changing text/clock overlay,
  so its output will not byte-match a fixed reference. Use a static source to try
  that path.
- **The `mxlsink` `libmxl` fix is baked into the build.** Both the host bootstrap
  and `tools/build-tools-image.sh` now add the symlink as a final image layer, so
  a freshly built `mxl-tools:latest` runs `mxlsink` unprivileged. To apply it to
  an **older, already-built** image without a full rebuild, layer it on:
  ```sh
  docker build -t mxl-tools:latest -f- . <<'EOF'
  FROM mxl-tools:latest
  USER root
  RUN L="$(find /usr/lib -name 'libmxl.so*' | sort | head -1)" \
   && mkdir -p /root/mxl/build/Linux-Clang-Release/lib \
   && ln -sf "$L" /root/mxl/build/Linux-Clang-Release/lib/libmxl.so \
   && chmod o+x /root && chmod -R o+rX /root/mxl
  USER mxl
  EOF
  ```
- To also build the Fabric tools (`mxl-fabrics-info`, `mxl-fabrics-demo`), add
  `-DMXL_ENABLE_FABRICS_OFI=ON` to the Dockerfile's `cmake` configure step — the
  basis for a future cross-host exercise.

[Back to the exercise index](readme.md)

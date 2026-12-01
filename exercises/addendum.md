# Addendum — MXL internals reference

Reference notes to augment the workshop as it evolves. These cover MXL SDK
concepts we dug into: the tool set, how a flow's `data` file is decoded, the
`access`/`lastReadTime` mechanism, the v210 video layout, and audio channel
ordering. File/line references point at the `dmf-mxl/mxl` SDK source.

## 1. SDK tools and where they live

The SDK builds these CLI tools (`tools/` in the SDK). All build by default
**except** the Fabric tools, which are gated behind `-DMXL_ENABLE_FABRICS_OFI=ON`
(`tools/CMakeLists.txt`).

| Tool | Purpose |
|------|---------|
| `mxl-info` | Inspect the domain / a flow (decodes the flow `data` file) |
| `mxl-video-probe` | Verify video grains; reports delivery rate, latency (min/mean/max), jitter; optional byte/order check vs a reference file |
| `mxl-data-probe` | Read a Data/ANC flow and print RFC-8331 ANC elements |
| `mxl-gst-sink` | Render a flow to a GStreamer window (`autovideosink`) — native preview |
| `mxl-gst-testsrc` | Writer: generate test video/audio into a flow |
| `mxl-gst-looping-filesrc` | Writer: loop a transport-stream file into a flow |
| `mxl-fabrics-info` / `mxl-fabrics-demo` | Cross-host transfer (libfabric: tcp/verbs/efa/shm) — **only with `-DMXL_ENABLE_FABRICS_OFI=ON`** |

Availability notes:
- The CBC exercise images (`ghcr.io/cbcrc/*`) bundle **only `mxl-info`** (the reader image copies just that binary). The other tools come from an SDK build (the workshop's `mxl-tools` image).
- **`mxl-video-probe` postdates v1.1.0** — it exists only on `main`, not on `release/v1.1` or any tag. `mxl-data-probe` and `mxl-info` are in v1.1.0.

## 2. Inspecting a flow: `mxl-info` and the `data` file

Each `<flow-id>.mxl-flow/` directory has a `data` file — the memory-mapped
`mxlFlowInfo` struct. You don't parse it by hand; `mxl-info` opens the flow via
the SDK and prints it.

```sh
mxl-info -d <domain> -l            # list all flows
mxl-info -d <domain> -f <flow-id>  # decode one flow's mxlFlowInfo
```

`mxlFlowInfo` = immutable `mxlFlowConfigInfo` + mutable `mxlFlowRuntimeInfo`:

| Field | Half | `mxl-info` surfaces as |
|-------|------|------------------------|
| data format | config | flow type (Video / Audio / Data / Event) |
| grain rate / sample rate | config | `Grain/sample rate` |
| grain count, slice sizes (discrete) | config | `Grain count` |
| channel count, buffer length (continuous) | config | audio fields |
| payload location, batch hints | config | detail fields (`-v`) |
| head index | runtime | `Head index` |
| last write time, last read time (ns since epoch) | runtime | used for `Latency` / active state |

Run it twice a second apart to watch the runtime half (head index, times)
advance. Programmatic access uses the same SDK calls (C API / Rust `mxl` crate);
`mxl-info` is the thin CLI over them.

## 3. The `access` file, `lastReadTime`, and the DomainWatcher

The `<flow>.mxl-flow/access` file is the **reader → writer notification** path.

- A **reader touches `access`** on **every successful grain read**, with no
  throttling: `futimens(UTIME_NOW)` sets the file's **atime** (mtime left
  untouched) — `PosixDiscreteFlowReader.cpp`, after `getGrainImpl` returns
  `MXL_STATUS_OK`. So the update cadence equals the read cadence: roughly the
  **frame rate** for video (~30/s at 1080p30), and per sample-read batch for
  continuous/audio.
- The **writer side runs a `DomainWatcher`** (not a "FlowWatcher"), which is
  **event-driven via `inotify` + `epoll`** — `inotify_add_watch(..., IN_ACCESS | IN_ATTRIB)`
  (`DomainWatcher.cpp`). It is **not** polled on an interval; it reacts to each
  touch and updates the flow's runtime `lastReadTime`.
- **No reader → `access` isn't touched → `lastReadTime` stops advancing.** That's
  how a writer detects "nobody is reading."
- **Read-only domain:** the reader can't `open()` the access file, so
  `lastReadTime` never updates even though reading works — the stale-`lastRead` /
  `Active=false` behavior seen on read-only mounts. (The explicit `futimens`
  overrides a `noatime` mount, so `noatime` does not suppress these updates.)

Monitoring the updates (needs a reader actively pulling grains):
```sh
FLOW=<flow-id>; F=/Volumes/mxl/domain_1/$FLOW.mxl-flow/access
watch -n0.5 "stat -c 'atime: %x' $F"      # raw atime ticking
inotifywait -m -e attrib -e access "$F"    # one event per grain read
mxl-info -d /domain -f $FLOW               # the MXL-level effect (latency / last read)
```

## 4. v210 video format and grain layout

MXL carries uncompressed video as **QuickTime v210** (MXL data-format code `7`),
signaled as **`video/v210`** in the NMOS `flow_def.json` and as
`video/x-raw,format=v210` in GStreamer.

- **Uncompressed, 10-bit, 4:2:2 YCbCr.** 10-bit = 1024 levels/sample; 4:2:2 = full
  luma per pixel, chroma shared across horizontal pairs.
- **Packing:**

  | Unit | Size | Holds |
  |------|------|-------|
  | 10-bit component | 10 bits | one Y, Cb, or Cr sample |
  | 32-bit word | 4 bytes | 3 components (30 bits + 2 padding) |
  | packing block | 16 bytes (4 words) | 12 components = **6 pixels** |

  Six 4:2:2 pixels = 6 Y + 3 Cb + 3 Cr = 12 components → four 32-bit words → 16 bytes.
- **A grain = one complete frame**, preceded by an **8192-byte grain header**
  (skip it when reading raw payload). Lines per frame = the flow's `frame_height`.
- **Size math (1080p):** 1920 px ÷ 6 × 16 B = 5120 B/line × 1080 lines =
  **5,529,600 B ≈ 5.5 MB per grain**.
- MXL stores the **active raster only** — no vertical blanking (so 1080 active
  lines, not the 1125 total of the signal standard). Ancillary data (captions,
  ST 2038) rides in a **separate Data flow**, not in the video grain.

Read one grain back to a PNG with FFmpeg (active-raster, header skipped):
```sh
tail -c +8193 <grain-file> | ffmpeg -f rawvideo -pix_fmt yuv422p10le -s 1920x1080 -c:v v210 -i pipe:0 out.png
```

## 5. Audio: interleaved vs planar (de-interleave)

MXL **continuous (audio) flows store samples planar (non-interleaved)**:

- **Interleaved:** `C0 C1 C0 C1 …` (channels alternate per sample instant).
- **Planar / de-interleaved:** all of channel 0, then all of channel 1, … This is
  MXL's layout — seen in `mxlsink`'s caps (`layout=non-interleaved`) and in the
  Fabrics docs ("all samples of channel 0 followed by all samples of channel 1…").

So an interleaved audio source must be **de-interleaved** on the way into an MXL
audio flow (GStreamer `deinterleave`; `interleave` reverses it).

Don't confuse **de-interleave** (audio channel layout) with **de-interlace**
(video fields → progressive frames, GStreamer `deinterlace`).

## 6. Domain-level configuration: `options.json`

A domain's runtime behavior is configured by an optional **`options.json` at the
root of the domain** (e.g. `/Volumes/mxl/domain_2/options.json`), read once when
the SDK opens the domain (`lib/internal/src/Instance.cpp`). It is per-domain, not
per-flow; it does not live in the `<flow-id>.mxl-flow/` subdirectories. If the
file is absent, defaults apply. Options are keyed by versioned URN
(`urn:x-mxl:option:<name>/<version>`) so new keys can be added later without
breaking old files; unknown keys are ignored.

At this SDK commit there is exactly one option (`docs/Configuration.md`):

| Option | Value | Default |
|--------|-------|---------|
| `urn:x-mxl:option:history_duration/v1.0` | Ringbuffer depth, in nanoseconds | **200,000,000 ns (200 ms)** |

`history_duration` is how far behind the live write head the domain keeps samples
readable before the ring overwrites them. A reader that falls further behind than
this window can no longer read the old data and must resync to a recent index —
the same `oldest_readable_index` boundary the `mxlsrc` reader enforces. Larger =
slow/late readers survive longer, at the cost of memory; smaller = less memory,
readers must stay closer to real time.

Example (widen to 500 ms, as exercise-2 does):
```json
{
    "urn:x-mxl:option:history_duration/v1.0": 500000000
}
```

Gotcha: a typo in the domain directory name (copying to `domain_22` instead of
`domain_2`) lands the file outside any opened domain, so the SDK never reads it
and the 200 ms default silently stays in effect — verify with
`cat /Volumes/mxl/<domain>/options.json` against the domain the reader/writer
actually opened.

### How `history_duration` sets the ring size (grain count)

The number of grain files in a flow's `grains/` dir (`data.0 … data.N`) is the
ring-buffer depth, computed from the domain's `history_duration` and the flow's
own `grain_rate` by **truncating integer division** (`Instance.cpp:290`):

```cpp
grainCount = _historyDuration * grainRate.numerator
           / (1'000'000'000ULL * grainRate.denominator);
```

i.e. `grainCount = floor(history_duration_s × grain_rate)`. For a 29.97 fps flow
(30000/1001):

| Domain | `history_duration` | Computed | Grain files |
|--------|--------------------|----------|-------------|
| default | 200 ms | 200e6 × 30000 / (1e9 × 1001) = 5.994 | **5** (`data.0…4`) |
| exercise-2 | 500 ms | 500e6 × 30000 / (1e9 × 1001) = 14.985 | **14** (`data.0…13`) |

Two consequences:

- **It floors, never rounds up.** 500 ms at 29.97 computes 14.985 but you get 14
  grains, so the ring holds slightly *less* than the nominal history (~467 ms at
  14 grains, not 500 ms). The fractional grain is dropped.
- **The count also depends on the flow's `grain_rate`.** Two flows with the same
  `history_duration` but different rates get different grain counts. So a grain-count
  difference between domains can come from either lever — confirm the rate with
  `mxl-info -d <domain> -f <flow-id>` (`Grain/sample rate` + `Grain count`) before
  attributing it to the option.

**Audio (continuous) flows** size a `bufferLength` (samples per channel) the same
way but divide by **500M instead of 1B** (`Instance.cpp:317`), making the ring
**twice** the history duration — only half the buffer is readable behind head at
any instant, so the effective readable window still matches `history_duration`.
This is the SDK-side origin of the `oldest_readable_index = head − ring/2`
boundary the `mxlsrc` reader enforces.

## 7. Exercise-3 topology: two writers, one domain, MXL→WebRTC

Exercise-3 (`docker/exercise-3/docker-compose.yml`) demonstrates full decoupling:
multiple independent writers and readers share one in-memory MXL domain
(`/Volumes/mxl/domain_1`, bind-mounted as the `mxl-domain` volume → `/domain`),
with no writer or reader aware of the others.

| Service | Image / binary | Role | Direction |
|---------|----------------|------|-----------|
| `writer-media-function` | `mxl-writer` / `mxl-gst-testsrc` | Producer: synthetic v210 test pattern ("Original Flow", group `demo-app-writer`, `v210_flow.json`) | → domain |
| `clip-player-function` | `mxl-clip-player` / `mxl-gst-looping-filesrc` | Producer: loops `sizzle.ts` (writes via the C writer API, not `mxlsink`) | → domain |
| `reader-media-function` | `mxl-reader` | Consumer: interactive (`tty`), **read-only** mount | domain → |
| `webrtc-player` | `mxl2webrtc` | Consumer: reads domain, encodes, WHIP-publishes | domain → mediamtx |
| `mediamtx` | `bluenviron/mediamtx` (`network_mode: host`) | WebRTC server: WHIP ingest → browser | mediamtx → browser |

The clip player is **one of two sources**, not the WebRTC path. The MXL→WebRTC
pipeline is the `webrtc-player` + `mediamtx` pair:

```
MXL domain → mxl2webrtc (reader + encode + WHIP publish)
           → mediamtx   (WHIP ingest :8889 → WebRTC serve)
           → browser
```

Wiring (env on `webrtc-player`):
- `MXL_DOMAIN=/domain` — reads the shared in-memory ring.
- `MEDIAMTX_WHIP_URL=http://host.docker.internal:8889/mxl2webrtc/whip` — publishes
  into mediamtx over WHIP (WebRTC-HTTP Ingest). `mediamtx` runs `network_mode: host`,
  so the bridged `webrtc-player` reaches it via `host.docker.internal` +
  `extra_hosts: host-gateway`.
- `MEDIAMTX_WEBRTC_URL=http://localhost:8889` — the URL the browser uses to pull
  the stream back out as WebRTC.

Notes:
- The `clip-player-function` runs as **root** (no `user:`) because its entrypoint
  `apt-get install`s `gstreamer1.0-libav` (GPL, omitted from the image) at first
  start to get `avdec_*` for the H.264/AAC in `sizzle.ts`. The other containers
  pin `user: 1000:1000`.
- With two producers writing two flows into one domain, which flow `mxl2webrtc`
  renders is not set by env in the compose — it's by discovery/default or baked
  into the image. If the browser shows the wrong source, that selection is the knob.

## 8. Exercise-4 topology: the DMF app ecosystem

Exercise-4 is ~9 independent GStreamer+MXL micro-apps, each with its own web UI
and FastAPI (`/docs`), all plugged into one shared MXL domain (`domain_1`). You
drive the graph from browser UIs **in Firefox on the DCV desktop** (the `:96xx`
URLs are localhost on the instance, not your laptop). Each app reads flow(s) from
the domain and publishes a new flow back; you create the links at runtime by
telling each UI which flow-id to read.

Drawn in the GStreamer pad-box convention — every app is an "element", and its
MXL flows are its "pads". Unlike real GStreamer, a pad here is an MXL flow-id and
the link is shared memory, so one src flow can be read by many sinks at once
(free fan-out), and every box is a separate process.

Legend:

```
 SOURCE app (writer)         PROCESSING app (filter)         OUTPUT app (sink)
┌────────────────────┐     ┌────────────────────────┐     ┌────────────────────┐
│ Test Generator     │     │ Input Selector         │     │ MXL2WebRTC         │
│             ╔═════╗│     │╔══════╗        ╔═════╗ │     │╔══════╗            │
│             ║ src ║│     │║ sink ║        ║ src ║ │     │║ sink ║            │
│             ╚═════╝│     │╚══════╝        ╚═════╝ │     │╚══════╝            │
└────────────────────┘     └────────────────────────┘     └────────────────────┘
 only writes a flow         reads flow(s), writes a flow     only reads a flow
```

Full graph (every arrow is an MXL flow carried through `domain_1`):

```
  SOURCES                          PROCESSING                        OUTPUT

┌──────────────────┐
│ HLS2MXL    :9603 │──╗
│           ╔═════╗│  ║
│           ║ src ║│  ║
│           ╚═════╝│  ║
└──────────────────┘  ║  video program flows
                      ║   ┌────────────────────────┐   ┌────────────────────────┐
┌──────────────────┐  ║   │ Input Selector   :9604 │   │ HTML5 Keyer      :9605 │
│ File Player:9602 │──╬══>│╔══════╗        ╔═════╗ │   │╔══════╗        ╔═════╗ │
│           ╔═════╗│  ║   │║ sink ║        ║ src ║ │══>│║ sink ║        ║ src ║ │══╗
│           ║ src ║│  ║   │╚══════╝        ╚═════╝ │   │╚══════╝        ╚═════╝ │  ║
│           ╚═════╝│  ║   └────────────────────────┘   └────────────────────────┘  ║ keyed
└──────────────────┘  ║    (picks 1 of N sources)       (overlays SPX graphics)    ║ video
                      ║                                                            ║
┌──────────────────┐  ║                                                            ║  ┌───────────────────┐
│ Test Gen   :9600 │──╝                                                            ╚═>│ MXL2WebRTC  :9601 │
│           ╔═════╗│                                                                  │╔═══════╗          │
│           ║ src ║│                                                                  │║ video ║          │
│           ╚═════╝│                                                                  │╚═══════╝          │──> browser
└──────────────────┘                                                                  │╔═══════╗          │   (WebRTC)
                                                                                      │║ audio ║          │
┌──────────────────┐        ┌────────────────────────┐                                │╚═══════╝          │
│ WebRTC2MXL :9606 │══════> │ Audio Mix              │        mixed audio             └───────────────────┘
│           ╔═════╗│  audio │╔══════╗        ╔═════╗ │                                         ▲
│           ║ src ║│        │║ sink ║        ║ src ║ │═════════════════════════════════════════╝
│           ╚═════╝│        │╚══════╝        ╚═════╝ │
└──────────────────┘        └────────────────────────┘

┌─────────────────────────────────────────────────────────┐
│ MXL Info GUI  :9699   (read-only observer)              │
│╔══════╗                                                 │
│║ sink ║  attaches to every flow in the domain           │
│╚══════╝                                                 │
└─────────────────────────────────────────────────────────┘
```

- Four pure sources (src only): `HLS2MXL`, `File Player`, `Test Generator`,
  `WebRTC2MXL`. Three filters (sink + src): `Input Selector`, `HTML5 Keyer`,
  `Audio Mix`. One true sink: `MXL2WebRTC` (two sink pads — keyed video + mixed
  audio — and no MXL src; video leaves the fabric here to the browser).
- `MXL Info GUI` (`:9699`) is the observability tap: a read-only reader on every
  flow. Use it to watch flows appear, head index advance (live writer), and
  `lastReadTime` update (a downstream app attached) — the mechanisms in §2-§3.
- App URLs and the HLS reference streams are in `exercise-4.md`; the HTML5 Keyer
  needs `shm_size: 1gb` (Chromium renderer).

### Getting a keyed graphic on air (the two gotchas)

Reproducing the keyer → SPX graphics path has two non-obvious blockers. Both cost
real time the first time through.

**1. Cross-container URLs must use the compose service name, not `localhost`.**
The HTML5 Keyer (`:9605`) asks for an "HTML5 Graphics URL". The SPX renderer page
is served by the `spx-server` container. Entering `http://localhost:5660/renderer`
fails: the keyer's Chromium runs *inside its own container*, where `localhost` is
that container, not the host or SPX. The page load is refused, the overlay branch
produces no frames, and the keyer pipeline dies with:

```
Pipeline error: gst-stream-error-quark: Internal data stream error. (1)
```

This generic GStreamer error means an element got no data — here, the overlay
source. Fix: address SPX by its compose service name, which resolves on the shared
compose network from inside the keyer:

```
http://spx-server:5660/renderer
```

The same rule applies to every app-to-app URL in exercise-4 (e.g. MXL2WebRTC →
mediamtx uses `host.docker.internal:8889` because mediamtx is `network_mode: host`).
`localhost` only works from your DCV-desktop browser, never from one container to
another. When the keyer stays `PUBLISHING` with no error, the renderer loaded.

**2. SPX ships with no project/rundown — only templates.** `start.sh` unpacks
`./data/spx-server/spx-server.tar.xz` (with `tar --skip-old-files`) into the SPX
data tree. That tarball installs the `softpix` template pack under
`ASSETS/templates/softpix/html/...` but leaves `DATAROOT` empty, so SPX's "Choose
a project" list is blank and the keyer overlay is transparent (healthy pipeline,
nothing to show). SPX's data root is `DATAROOT` (`config.json` → `"dataroot":
"./DATAROOT"`); the `recents` entries in that config are from the image author's
machine and point at folders that don't exist.

To get a visible overlay you build the graphic yourself. The SPX hierarchy is
**Project → assigned templates → Rundown → Items**:

1. SPX UI (`http://localhost:5660`, host browser — direct, no container issue):
   PROJECTS → NEW → name the project (e.g. `MXL`).
2. In Project Settings, under "Templates assigned to this project", click `+` and
   browse `Installed templates → softpix → html → Template_Pack_x.y.z`. Assign a
   template — `NAME_LEFT.html` is the simplest lower-third. (`TITLE_2_STEPS`,
   `BUMPER`, `INFO_*`; `TICKER_*` need an Excel/RSS feed.)
3. Open the rundown controller (breadcrumb `MXL`, or `/gc/<project>/<rundown>`).
4. Click `+` to add a NAME LEFT item, fill its text fields, Save.
5. Select the item → PLAY (`▶` / F2) to take it on air; STOP ALL / F1 animates it
   out. The graphic keys over the MXL background in the `:9601` player.

- Leave the project's "Static background image" as **None (Transparent)** — the
  keyer supplies the background (the MXL flow); SPX must render transparent so the
  alpha keys correctly.
- The "NO LICENSE" banner is fine — unlicensed SPX plays/stops graphics; only some
  advanced APIs are restricted.
- A burned-in timecode/clock on the color bars is the Test Generator's own pattern,
  not the SPX overlay. The overlay only appears after you PLAY an SPX item.

### Workshop preconfig (what the instance seeds vs. what stays manual)

To spare attendees gotcha #2, the instance `bootstrap.sh` pre-seeds an SPX project
after cloning the hands-on repo. It writes a project `mxl` into
`docker/exercise-4/data/spx-server/DATAROOT/mxl/` — `profile.json` (NAME_LEFT
assigned) plus `data/AWS DMF MXL.json` (a rundown with one NAME_LEFT lower-third,
`onair: false`). Because `start.sh` extracts the SPX tarball with
`tar --skip-old-files` and that tarball's `DATAROOT` is empty, the seeded files
survive. Result: SPX opens with the `mxl` project in the list; the attendee opens
it and presses PLAY — no project-building. The files are owned `1000:1000` to
match the SPX container user. Pin the clone (`MXL_HANDS_ON_COMMIT` in
`bootstrap.sh`) to the commit this layout was tested against so the seed path can't
drift.

Gotcha #1 (the keyer graphics URL) is **not** preconfigured: the `html5-keyer`
image exposes no URL env (only `MXL_DOMAIN` and `KEYER_DEFAULT_MODE`), so the
default is baked into the image and a compose override can't change it. The
attendee still types `http://spx-server:5660/renderer` once. The clean full fix is
an upstream change to the keyer image adding a `KEYER_DEFAULT_GRAPHICS_URL` env the
overlay could set; until then, document the exact string in the exercise steps.

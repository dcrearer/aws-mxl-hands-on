# Exercise 1 — single writer and single domain

## Synopsis

We set up two Docker containers: one MXL writer to generate a video flow and one
MXL reader to consume it. This introduces the fundamental MXL concepts:

- **MXL Domain** — the directory structure where all MXL flows are stored.
- **NMOS IS-04 Flow Resource Definition** — a JSON file that uniquely describes
  an MXL flow within the domain.

You then use the `mxl-info` tool to list and inspect the flow in the domain.

```
Node / EC2 host
  ┌───────────────┐        ┌───────────────┐
  │ docker: writer│        │ docker: reader│
  │ GStreamer     │        │ GStreamer     │
  │   → MXL SDK ─┐│        │┌── MXL SDK →  │
  └──────────────┼┘        └┼──────────────┘
                 ▼          ▲
        tmpfs /Volumes/mxl/domain_1
```

All of this runs over SSH — no desktop needed.

## Steps

1. Go to the exercise 1 folder:
   ```sh
   cd ~/mxl-hands-on/docker/exercise-1
   ```
1. Look at the compose file and notice the volume shared by both containers:
   ```sh
   cat docker-compose.yaml
   ```
1. Confirm the MXL domain exists on tmpfs (see the preflight in
   [readme.md](readme.md) if `domain_1` is missing after a reboot):
   ```sh
   df -h /Volumes/mxl && ls /Volumes/mxl/domain_1
   ```
1. Start the containers:
   ```sh
   docker compose up -d
   ```
1. Look at the running containers:
   ```sh
   docker compose ps
   ```
1. Look at the MXL domain as seen by the reader:
   ```sh
   docker exec exercise-1-reader-media-function-1 ls /domain
   ```
1. Store the writer's video and audio flow IDs in shell variables:
   ```sh
   FLOW1V_ID=5fbec3b1-1b0f-417d-9059-8b94a47197ed
   FLOW1A_ID=b3bb5be7-9fe9-4324-a5bb-4c70e1084449
   ```
1. Inspect the video flow folder:
   ```sh
   docker exec exercise-1-reader-media-function-1 ls -l /domain/$FLOW1V_ID.mxl-flow
   ```
1. Inspect the audio flow folder:
   ```sh
   docker exec exercise-1-reader-media-function-1 ls -l /domain/$FLOW1A_ID.mxl-flow
   ```
1. Look at the same structure on the host:
   ```sh
   ls -l /Volumes/mxl/domain_1 \
     && ls -l /Volumes/mxl/domain_1/$FLOW1V_ID.mxl-flow \
     && ls -l /Volumes/mxl/domain_1/$FLOW1A_ID.mxl-flow
   ```
1. Confirm the domain is mounted in RAM (`tmpfs`):
   ```sh
   df -h /Volumes/mxl
   ```
1. Look at the NMOS IS-04 flow definition for the video flow:
   ```sh
   docker exec exercise-1-reader-media-function-1 cat /domain/$FLOW1V_ID.mxl-flow/flow_def.json | jq
   ```
1. Do the same for the audio flow:
   ```sh
   docker exec exercise-1-reader-media-function-1 cat /domain/$FLOW1A_ID.mxl-flow/flow_def.json | jq
   ```
1. Look at the grain files on the host and confirm the count matches the grain
   count you will see from `mxl-info`. There is no grain folder for audio; audio
   samples live in a single continuous buffer
   ([explanation](https://github.com/dmf-mxl/mxl/blob/main/docs/Architecture.md)):
   ```sh
   ls -l /Volumes/mxl/domain_1/$FLOW1V_ID.mxl-flow/grains
   ```
1. Use `mxl-info` to inspect the live video flow. Unlike the CBC Mac setup, this
   is a native Linux host, so `Active` correctly shows `true`. Prefix with
   `watch` for a live view:
   ```sh
   docker exec exercise-1-reader-media-function-1 /app/mxl-info -d /domain -f $FLOW1V_ID
   ```
1. Inspect the audio flow:
   ```sh
   docker exec exercise-1-reader-media-function-1 /app/mxl-info -d /domain -f $FLOW1A_ID
   ```
1. Convert a single grain (one video frame) to a PNG with FFmpeg. The grain is
   V210, so FFmpeg can decode the raw data directly; skip the first 8192 bytes
   (the MXL grain header). `tail -c +8193` drops the header instantly — avoid
   `dd ibs=1`, which copies the ~5.5 MB grain one byte at a time and looks
   frozen. An ephemeral container runs FFmpeg so nothing is installed on the host:
   ```sh
   tail -c +8193 /Volumes/mxl/domain_1/$FLOW1V_ID.mxl-flow/grains/data.1 | \
   docker run --rm -i -v "$(pwd)":/config linuxserver/ffmpeg \
     -f rawvideo -pix_fmt yuv422p10le -s 1920x1080 -c:v v210 -i pipe:0 /config/out.png
   ```
1. View `out.png` (written to the current folder). Open it from the DCV desktop
   with the file manager / image viewer, or copy it to your Mac with
   `scp ubuntu@<ip>:~/mxl-hands-on/docker/exercise-1/out.png .`.
1. Shut down the containers:
   ```sh
   docker compose down
   ```
1. Look at the domain again and notice the flow files are gone:
   ```sh
   ls /Volumes/mxl/domain_1
   ```

## Extra information

The MXL domain is the central shared-memory space where all media flows and their
metadata reside.

### MXL domain file structure

For `${mxlDomain}` (here `/Volumes/mxl/domain_1`):

| Path | Description |
|:---|:---|
| `${mxlDomain}/` | Base directory of the MXL domain |
| `${mxlDomain}/${flowId}.mxl-flow/` | Resources for the flow `${flowId}` |
| `${mxlDomain}/${flowId}.mxl-flow/data` | Flow header: ring-buffer metadata, memory-mapped by readers and writers |
| `${mxlDomain}/${flowId}.mxl-flow/flow_def.json` | NMOS IS-04 flow resource definition |
| `${mxlDomain}/${flowId}.mxl-flow/access` | Touched by readers to update `lastReadTime` |
| `${mxlDomain}/${flowId}.mxl-flow/grains/` | Directory of individual grains |
| `${mxlDomain}/${flowId}.mxl-flow/grains/${grainIndex}` | Grain header and optional payload, memory-mapped by readers and writers |

### tmpfs and memory-mapped I/O

`df -h` shows the domain lives on `tmpfs` — a filesystem that resides entirely in
RAM, not on disk. This is a deliberate MXL design choice that enables zero-copy
media exchange between processes on the same host.
See <https://www.kernel.org/doc/html/latest/filesystems/tmpfs.html>.

### NMOS IS-04 flow definition

`flow_def.json` uniquely describes the flow. Key fields:

- `id` — the flow UUID.
- `label` — human-readable name.
- `media_type` — the in-memory data model; `video/v210` is uncompressed 10-bit
  YCbCr 4:2:2 video.
- `frame_width`, `frame_height`, `interlace_mode`, `colorspace`, `components`, … —
  the technical spec of the flow.

### Interpreting `mxl-info`

- `Grain count` — depth of the circular buffer: how many historical grains are
  retained before the writer overwrites them.
- `Latency (grains, ms)` — time between the latest grain's timestamp and now.
  At 29.97 fps each grain is ~33.37 ms; at 48 kHz, 720 audio samples is ~15 ms.
- `Grain/sample rate` — nominal frame rate (video) or sample rate (audio) from
  the NMOS IS-04 definition.

[Back to the exercise index](readme.md)

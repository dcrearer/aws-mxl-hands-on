# Exercise 12 — probe the MXL C ABI with mxl-api-bench

## Synopsis

Exercise 5 looked at *flows and grains* with the SDK probe tools. This exercise
looks one layer down, at the **C ABI itself**. [`cbcrc/mxl-api-bench`](https://github.com/cbcrc/mxl-api-bench)
exposes all **42 MXL C ABI calls** as queueable steps across parallel "lanes"
(independent threads that never share handles) and times each one. Nothing is
simulated — every log entry is a real `libmxl` call with its own `duration_us`,
so you can see what status codes actually mean, how calls behave at boundaries,
and which recovery strategies work. It also surfaces several real SDK quirks (see
`FINDINGS.md` in the repo).

A C++ backend links `libmxl` directly and serves both a REST API and a React UI
on **one port (9607)**. You drive it from **Firefox on the DCV desktop**, so the
UI stays on loopback and nothing is exposed to the internet.

This is a standalone CBC tool, not part of the mxl-stack (exercises 6–11); it
uses its own domain and does not touch `~/mxl-stack` or the CBC `~/mxl-hands-on`
compose stacks. Bring any of those down first so the ABI timings are clean.

## The image (pre-pulled on fresh deploys)

The host bootstrap already cloned the repo to `~/mxl-api-bench` and pulled the
**published** image (`ghcr.io/cbcrc/mxl-api-bench:latest`, `linux/amd64`) via
`docker-compose.published.yml` — there is **no source build** to wait on (unlike
the exercise-5 tools image). Confirm it is present:

```sh
docker image inspect ghcr.io/cbcrc/mxl-api-bench:latest >/dev/null 2>&1 \
  && echo ready || docker compose -f ~/mxl-api-bench/docker-compose.published.yml pull
```

## Preflight (run once per SSH session)

The published compose binds a **host domain directory** into the container and
expects a `domain_def.json` inside it before `up`. The tmpfs is wiped on reboot,
so seed a dedicated domain dir (kept separate from the CBC `domain_1`/`domain_2`
so its flows don't mix with the other exercises):

```sh
findmnt /Volumes/mxl || sudo mount /Volumes/mxl
sudo mkdir -p /Volumes/mxl/apibench
sudo chown 1000:1000 /Volumes/mxl/apibench
cp ~/mxl-api-bench/domain_def.json /Volumes/mxl/apibench/
```

`MXL_DOMAIN_DEVICE` tells the compose file which host dir to bind (it defaults to
`/Volumes/mxl/domain_1`); point it at the dedicated dir above. Export it in the
same shell you run `docker compose` from so the substitution takes effect.

## Steps

1. Start the bench against the dedicated domain:
   ```sh
   cd ~/mxl-api-bench
   export MXL_DOMAIN_DEVICE=/Volumes/mxl/apibench
   docker compose -f docker-compose.published.yml up -d
   docker compose -f docker-compose.published.yml logs --tail=20   # should reach "listening on :9600"
   ```
1. **Open the UI in Firefox on the DCV desktop:** `http://localhost:9607`.
   The backend serves both the API and the frontend on this one port.
1. Tour the **ABI call list** (`GET /abi-calls`, shown in the UI). These are the
   42 C ABI entry points the tool can queue — creating/destroying flows, opening
   readers and writers, committing and reading grains, sync groups, and garbage
   collection.
1. Build and run a scenario by hand. In the **Builder**, queue a few calls on a
   lane (e.g. create a flow → open a writer → commit a grain → open a reader →
   read it), then use the **Transport** controls — **Run / Pause / Step / Reset**
   — to execute them. Watch the log: each entry is one real ABI call with its
   `duration_us` and the status code it returned.
1. Run the bundled scenarios to see specific behaviours. Pick them from the
   scenario list in the UI (saved under `scenarios/` in the repo):
   - `01-video-write-read` / `02-audio-write-read` — the write→read baseline and
     its propagation delay.
   - `03-late-reader` — a reader that attaches after the writer has moved on; note
     that a stale reader returns `MXL_STATUS_OK` with stale data rather than an error.
   - `04-writer-conflict` — two writers contend; note `MXL_ERR_CONFLICT` is declared
     but never actually returned.
   - `07-sync-group` — a sync group with ≥2 members; watch it stop synchronizing
     after the first successful wait (a known SDK bug the tool was built to expose).
1. Read `~/mxl-api-bench/FINDINGS.md` alongside what you just saw — it documents
   each quirk with the ABI evidence behind it.
1. Tear down (this wipes the bench's flows from the domain dir):
   ```sh
   docker compose -f docker-compose.published.yml down
   ```

## Notes

- **The container runs as root**, so flows and log files it writes into
  `/Volumes/mxl/apibench` (and `~/mxl-api-bench/logs`) are root-owned. Clear the
  domain dir with `sudo rm -rf /Volumes/mxl/apibench` when you're done, or just
  reboot — the tmpfs is wiped either way. `mxlGarbageCollectFlows` (one of the ABI
  calls) also cleans up stale flows from within the tool.
- **The cross-NUMA scenarios (08–13, e.g. the transit-timing and 2160p copy
  studies) are hardware-sensitive and out of scope on this single `c5.2xlarge`.**
  They need the writer and reader pinned to *different NUMA nodes* (a multi-socket
  host) and, for the cross-host variants, both clocks on PTP — neither of which
  this single-socket single-host setup provides. The results are documented in the
  repo's `numa-guide.md`, `numa-results.md`, and the executive-summary file; read
  those rather than trying to reproduce them here.
- The dedicated `apibench` domain keeps these ABI experiments off the
  `domain_1`/`domain_2` sub-domains the other exercises use, so you can leave it in
  place without confusing exercises 1–5.

[Back to the exercise index](readme.md)

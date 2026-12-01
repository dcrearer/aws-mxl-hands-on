# Exercise 6 — stand up the mxl-stack core and tour the NMOS node model

## Synopsis

Exercises 1-5 shared one hard-coded domain. The mxl-stack functions work
differently: **each container is a full AMWA NMOS node** — it registers with an
NMOS IS-04 registry, writes its own MXL sub-domain, and exposes IS-05 receivers
and senders. A controller wires them together later (exercise 7). Here you bring
up the core chain and learn to read the node model.

```
Node / EC2 host (everything on host networking, one MXL root)
  registry (IS-04)  ◄── register ── test-player, multiviewer, scopes,
  crosspoint (IS-05 controller)      audio-mixer, replay, browser-source,
  mediamtx (WebRTC previews)         webrtc-monitor
                       tmpfs /Volumes/mxl/{player,multiviewer,...}
```

Nothing is routed yet — that is exercise 7. Run the
[shared preflight](readme.md#mxl-stack-exercises-610) first.

## Steps

Run steps 1-4 from SSH; do step 5 in the DCV desktop browser.

1. Go to the single-host stack and bring up the core chain (no profiles):
   ```sh
   cd ~/mxl-stack/compose/single-host
   docker compose up -d
   ```
   First start is quick because the images are pre-pulled. The core brings up the
   registry, crosspoint, mediamtx, test-player, multiviewer, scopes, audio-mixer,
   replay, browser-source and webrtc-monitor.
1. Watch them become healthy (a function is ready once it has registered):
   ```sh
   docker compose ps
   ```
1. Confirm the functions registered with the NMOS registry by asking its Query
   API how many senders it knows about (should be well above zero):
   ```sh
   curl -s http://localhost:3211/x-nmos/query/v1.3/senders | jq 'length'
   curl -s http://localhost:3211/x-nmos/query/v1.3/nodes \
     | jq -r '.[].label'          # one line per function = one NMOS node
   ```
1. Look at the MXL sub-domains the functions created under the shared root — each
   function owns its own directory, unlike the single `domain_1` of exercises 1-5:
   ```sh
   ls -l /Volumes/mxl
   ```
1. **On the DCV desktop**, open Firefox and visit each UI. They are control and
   monitoring surfaces; you will not see routed video until exercise 7.

   | UI | URL |
   |----|-----|
   | Test player | <http://localhost:8130> |
   | Multiviewer | <http://localhost:8110> |
   | Scopes | <http://localhost:8170> |
   | Audio mixer | <http://localhost:8190> |
   | WebRTC monitor | <http://localhost:8100> |
   | NMOS crosspoint (login `admin` / `admin`) | <http://localhost:8099> |

   In the test player, assign a pattern to **Output 1** (Outputs tab → pick a
   source → Play) so it is actively producing a flow. In the crosspoint, open the
   matrix and note that every function appears as rows (senders) and columns
   (receivers) — all currently unconnected.
1. Leave the stack running for exercise 7, **or** tear it down:
   ```sh
   docker compose down            # each function removes its own sub-domain (MXL_CLEANUP_ON_EXIT)
   ```

## Extra information

### One container, one NMOS node

Every function here implements AMWA NMOS IS-04 (discovery) and IS-05 (connection
management) with the MXL transport, [BCP-007-03](https://specs.amwa.tv/bcp-007-03).
That is the big change from the CBC exercises: flows are not matched by a shared
domain path but **advertised in a registry and connected by a controller**.

- **Registry** (`nmos-cpp`) — the IS-04 registration and query service. Functions
  register here; `NMOS_DNS_SD=false`, so they use its fixed address, not mDNS.
- **Crosspoint** — an IS-05 controller with a matrix view. It reads the registry
  and lets you connect a sender to a receiver (exercise 7).
- **MediaMTX** — a shared RTSP/WebRTC/HLS server. Functions publish low-rate
  H.264 previews to it; the browser plays them over WHEP.

### Why localhost works in the DCV browser

The services use `network_mode: host`, so they bind the host's interfaces. Firefox
on the DCV desktop runs *on the instance*, so `http://localhost:<port>` reaches
them, and the WebRTC previews (which the pages point at the host's own private IP)
stay on the box. Nothing is exposed to the internet.

### Ports at a glance

Web UIs: monitor 8100, multiviewer 8110, SRT gateway 8120, colour corrector 8140,
replay 8150, browser source 8160, scopes 8170, audio mixer 8190, crosspoint 8099.
Registry: 3210 registration, 3211 query. MediaMTX: 8889 WHEP, 8189 ICE.

[Back to the exercise index](readme.md)

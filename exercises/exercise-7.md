# Exercise 7 — route an MXL flow two ways: the crosspoint and raw IS-05

## Synopsis

This is the core skill of the whole mxl-stack: **routing is IS-05, and the
function UIs have no source picker.** You connect a sender to a receiver either
in the crosspoint controller or by `PATCH`ing the receiver yourself. You do both
here, on the same connection, so the second makes the first concrete.

```
test-player  ── "Test player" video/audio senders ─-┐
                                                    │  IS-05 connect
webrtc-monitor ◄── ch1 video/audio receivers ───────┘
        └─► MediaMTX ─► WebRTC ─► Firefox (DCV desktop)
```

Run the [shared preflight](readme.md#mxl-stack-exercises-610). The stack from
exercise 6 should be up (`docker compose up -d` in `~/mxl-stack/compose/single-host`
if not), with test-player Output 1 producing a pattern.

## Part A — route in the crosspoint (the easy way)

Do this in **Firefox on the DCV desktop**.

1. Open the crosspoint at <http://localhost:8099> and sign in (`admin` / `admin`;
   change it under Setup → Change Login & Password).
1. The matrix lists every MXL sender (rows) and receiver (columns). Connect, as
   separate video and audio takes:
   - **Test player** output 1 *video* → **WebRTC monitor** channel 1 *video*
   - **Test player** output 1 *audio* → **WebRTC monitor** channel 1 *audio*

   Click the sender, then the receiver (autotake, or stage then TAKE). Only
   senders and receivers of the same transport (MXL) can be joined.
1. Open the monitor at <http://localhost:8100>, go to the Multiview tab, and
   unmute channel 1. You should see the test pattern and hear its tone — proof the
   flow is flowing through shared memory and out over WebRTC.

## Part B — the same route by hand (IS-05)

Now do it over SSH with `curl`, so you see exactly what the crosspoint did. First
clear the channel-1 connection in the crosspoint (click the connected cell to
disconnect) so you are re-making it.

1. Find the test player's **video sender** and read its active MXL transport
   params — these carry the `mxl_domain_id` and `mxl_flow_id` a receiver needs:
   ```sh
   # list the player's senders (its NMOS node API is on 3282)
   curl -s http://localhost:3282/x-nmos/connection/v1.1/single/senders/ | jq -r '.[]'
   # pick the video sender id from the list, then read its active params
   SENDER=<video-sender-id>
   curl -s http://localhost:3282/x-nmos/connection/v1.1/single/senders/$SENDER/active \
     | jq '.transport_params'
   ```
   Note the `mxl_domain_id` and `mxl_flow_id` values printed.
1. Find the monitor's **channel-1 video receiver** (its node API is on 3242):
   ```sh
   curl -s http://localhost:3242/x-nmos/connection/v1.1/single/receivers/ | jq -r '.[]'
   RECEIVER=<ch1-video-receiver-id>
   ```
1. Stage and activate the connection on the receiver — this is the entire IS-05
   routing operation:
   ```sh
   curl -s -X PATCH -H 'content-type: application/json' \
     -d '{"master_enable":true,
          "activation":{"mode":"activate_immediate"},
          "transport_params":[{"mxl_domain_id":"<domain-id>","mxl_flow_id":"<flow-id>"}]}' \
     "http://localhost:3242/x-nmos/connection/v1.1/single/receivers/$RECEIVER/staged" | jq '.activation'
   ```
1. Confirm it took, and that the picture returns in the monitor:
   ```sh
   curl -s http://localhost:3242/x-nmos/connection/v1.1/single/receivers/$RECEIVER/active \
     | jq '{master_enable, transport_params}'
   ```
   Reload the monitor Multiview tab — channel 1 is live again. You just did by
   hand what one click in the crosspoint does.

## Steps to finish

1. Disconnect (either in the crosspoint, or `PATCH` with `"master_enable":false`).
1. Leave the stack up for exercise 8, or `docker compose down`.

## Extra information

- **Senders vs receivers.** A sender advertises a flow that exists in a domain
  (the test player makes one); a receiver is an input waiting to be pointed at a
  flow (the monitor channel). IS-05 connects a receiver *to* a sender's flow.
- **`mxl_domain_id` + `mxl_flow_id`** are the whole MXL transport: they tell the
  receiver which domain directory and which `*.mxl-flow` to map. On one host that
  is a local shared-memory read; across hosts the fabrics agent would mirror it.
- **Video and audio are separate flows**, so they route separately — a recurring
  theme (you will do it again for the mixer and FlowXer).
- The crosspoint is just a friendly front end over exactly the IS-05 `PATCH` you
  ran in Part B. Anything it can do, a script can do.

[Back to the exercise index](readme.md)

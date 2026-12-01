# Exercise 2 — multiple writers and multiple domains

## Synopsis

Building on Exercise 1, this shows how MXL handles **multiple concurrent flows**
and **domain separation**. You deploy two writers (each generating a unique flow)
and one reader, observe how the reader sees multiple flows on the **same domain**,
then **move one writer to a second domain** to see how flows are isolated.

```
Node / EC2 host
  writer_1 ─┐
            ├─► tmpfs /Volumes/mxl/domain_1 ─► reader
  writer_2 ─┘        (later: writer_2 ─► /Volumes/mxl/domain_2)
```

Entirely CLI — run over SSH.

## Steps

1. Go to the exercise 2 folder:
   ```sh
   cd ~/mxl-hands-on/docker/exercise-2
   ```
1. Confirm the second domain exists (created in the preflight; recreate if a
   reboot wiped the tmpfs):
   ```sh
   ls /Volumes/mxl/domain_2 || { sudo mkdir -p /Volumes/mxl/domain_2 && sudo chown 1000:1000 /Volumes/mxl/domain_2; }
   ```
1. Look at the compose file — two writers, all containers mapped to the same
   domain:
   ```sh
   cat docker-compose.yaml
   ```
1. Start the containers:
   ```sh
   docker compose up -d
   ```
1. Look at the running containers:
   ```sh
   docker compose ps
   ```
1. Look at the domain as seen by the reader; note the second video flow with a
   new UUID:
   ```sh
   docker exec exercise-2-reader-media-function-1 ls /domain
   ```
1. Store the second video flow ID. From the compose file, can you explain why the
   domain holds only 3 flows (not 4)?
   ```sh
   FLOW2V_ID=93abcf83-c7e8-41b5-a388-fe0f511abc12
   ```
1. Look at `domain_1` on the host:
   ```sh
   ls -l /Volumes/mxl/domain_1
   ```
1. List all flows in the domain with `mxl-info -l`:
   ```sh
   docker exec exercise-2-reader-media-function-1 /app/mxl-info -d /domain -l
   ```
1. Shut down the containers:
   ```sh
   docker compose down
   ```
1. Look at the alternate compose file in `./data` and diff it against the current
   one:
   ```sh
   diff docker-compose.yaml ./data/docker-compose.yaml
   ```
1. Swap in the alternate compose file (points writer 2 at `domain_2`):
   ```sh
   cp ./data/docker-compose.yaml .
   ```
1. Copy the domain options file into `domain_2` and look at it:
   ```sh
   sudo cp ./data/options.json /Volumes/mxl/domain_2
   cat /Volumes/mxl/domain_2/options.json
   ```
1. Start the containers again:
   ```sh
   docker compose up -d
   ```
1. Look at the domain as seen by the reader — only writer 1's flows appear now
   that writer 2 writes to a different domain:
   ```sh
   docker exec exercise-2-reader-media-function-1 ls /domain
   ```
1. Confirm both domains on the host hold their flows, isolated from each other:
   ```sh
   ls -l /Volumes/mxl/domain_1 && ls -l /Volumes/mxl/domain_2
   ```
1. Look at the grain count for the flow in `domain_2` — changed by the
   `options.json` applied to that domain:
   ```sh
   ls /Volumes/mxl/domain_2/$FLOW2V_ID.mxl-flow/grains
   ```
1. Shut down the containers:
   ```sh
   docker compose down
   ```
1. Restore the original compose file so the exercise can be re-run:
   ```sh
   git checkout docker-compose.yaml
   ```

## Extra information

### Multiple flows in one domain

Both writers contribute distinct flows to the same domain. MXL keeps them
separate through:

- **Unique `flowId`s** — each flow gets its own UUID.
- **Dedicated flow directories** — each `<flowId>.mxl-flow/` holds that flow's
  definition and grains, fully separate from others.
- **`mxl-info -l`** — lists every flow in a domain.

### Domains as isolation boundaries

Pointing writer 2 at `domain_2` writes to an entirely separate domain:

- **Logical isolation** — a reader configured for `domain_1` cannot see
  `domain_2` flows, and vice-versa.
- **Physical isolation** — the two domains are independent directory trees on the
  host `tmpfs`.

Use cases: security (scope access per domain), workload separation (isolate
playout from less critical work), organizational boundaries, resource management,
and distributed/scalable architectures.

The `options.json` you copied into `domain_2` sets the ring-buffer depth for that
domain, which is why its grain count differs.

[Back to the exercise index](readme.md)

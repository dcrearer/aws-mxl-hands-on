"""Workshop host configuration, resolved from CDK context.

Values are read from `-c key=value` on the CLI (or the `context` block in
cdk.json), with sensible defaults. The one value you must set for a real deploy
is `ip` — the operator CIDR allowed to reach the SSH / EC2 Instance Connect
port. It defaults to a non-routable placeholder so `cdk synth` works without it.

Example:
    uv run cdk deploy --all -c ip=203.0.113.4/32 -c instance_type=c5.2xlarge

Exercise 11 adds an opt-in MediaConnect flow (billed per hour, no free tier):
    uv run cdk deploy AwsMxlHandsOnMediaConnect -c mediaconnect=true \
        -c ip=203.0.113.4/32 -c contributor_cidr=198.51.100.7/32
"""

from dataclasses import dataclass

import aws_cdk as cdk

# A placeholder that grants no real access; overridden with -c ip=<cidr>.
_PLACEHOLDER_IP = "127.0.0.1/32"


def _as_bool(value: object, *, default: bool = False) -> bool:
    """Coerce a context value (string from -c, or bool from cdk.json) to bool."""
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class WorkshopConfig:
    region: str
    instance_type: str
    ip_cidr: str
    root_volume_gb: int
    tmpfs_size: str
    # Exercise 10 — opt-in second GPU host (FlowXer), deployed alongside the base
    # host rather than replacing it, so the base host's Elastic IP is untouched.
    gpu: bool
    gpu_instance_type: str
    # Exercise 11 — AWS Elemental MediaConnect (opt-in, billed per flow-hour).
    mediaconnect: bool
    contributor_cidr: str
    mediaconnect_return: bool
    mediaconnect_encryption: bool
    mediaconnect_latency_ms: int

    @staticmethod
    def from_app(app: cdk.App) -> WorkshopConfig:
        ctx = app.node.try_get_context
        ip_cidr = ctx("ip") or _PLACEHOLDER_IP
        return WorkshopConfig(
            region=ctx("region") or "us-west-2",
            instance_type=ctx("instance_type") or "c5.2xlarge",
            ip_cidr=ip_cidr,
            # 80 GB holds the CBC images, the mxl-tools build and every mxl-stack
            # image (the FlowXer CUDA image alone is several GB) with room to spare.
            root_volume_gb=int(ctx("root_volume_gb") or 80),
            # 4 GB of tmpfs covers the mxl-stack chains the exercises build; raise
            # toward 8 GB (and the instance RAM) for many 1080p flows at once.
            tmpfs_size=ctx("tmpfs_size") or "4G",
            # Opt-in: the GPU host stack is only synthesized/deployed when set, so
            # the base `--all` deploy never spins up a (costly) GPU instance.
            gpu=_as_bool(ctx("gpu")),
            # GPU instance type for the ex-10 FlowXer host. Defaults to g4dn.xlarge
            # (T4) for its wider capacity; override with -c gpu_instance_type=g5.xlarge
            # (A10G) when available. Both are datacentre cards with no NVENC limit.
            gpu_instance_type=ctx("gpu_instance_type") or "g4dn.xlarge",
            # Opt-in: the MediaConnect stack is only synthesized/deployed when set,
            # so the base `--all` deploy never incurs MediaConnect charges.
            mediaconnect=_as_bool(ctx("mediaconnect")),
            # Who may push the contribution feed to the flow's SRT-listener source.
            # Defaults to the operator IP; set to the host's public IP if you will
            # simulate the contributor from an SSH session on the host itself.
            contributor_cidr=ctx("contributor_cidr") or ip_cidr,
            # Also provision the MXL -> SRT return flow (doubles per-hour cost).
            mediaconnect_return=_as_bool(ctx("mediaconnect_return")),
            # SRT AES passphrase encryption (recommended on). Escape hatch to turn
            # off if the srt-password key type gives trouble on a given region.
            mediaconnect_encryption=_as_bool(ctx("mediaconnect_encryption"), default=True),
            # SRT buffer latency in ms; both ends negotiate the larger value.
            mediaconnect_latency_ms=int(ctx("mediaconnect_latency") or 200),
        )

    @property
    def ip_is_placeholder(self) -> bool:
        return self.ip_cidr == _PLACEHOLDER_IP

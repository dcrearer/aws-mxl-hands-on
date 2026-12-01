#!/usr/bin/env python3
"""CDK app: a single EC2 host for running the CBC MXL hands-on exercises.

Stacks (deployed in dependency order):
  AwsMxlHandsOnNetwork   -> VPC + public subnet
  AwsMxlHandsOnSecurity  -> instance role, DCV password secret, security group
  AwsMxlHandsOnCompute   -> the EC2 host + bootstrap user-data

Deploy:
  uv run cdk deploy --all -c my_ip=<your-ip>/32
"""

import os

import aws_cdk as cdk

from aws_mxl_hands_on.compute_stack import ComputeStack
from aws_mxl_hands_on.config import WorkshopConfig
from aws_mxl_hands_on.mediaconnect_stack import MediaConnectStack
from aws_mxl_hands_on.network_stack import NetworkStack
from aws_mxl_hands_on.security_stack import SecurityStack

app = cdk.App()
config = WorkshopConfig.from_app(app)

env = cdk.Environment(account=os.environ.get("CDK_DEFAULT_ACCOUNT"), region=config.region)

if config.ip_is_placeholder:
    # Not fatal for synth, but a deploy with this would expose SSH to nobody.
    cdk.Annotations.of(app).add_warning(
        "No -c ip=<cidr> set; SSH ingress uses a non-routable placeholder. "
        "Pass -c ip=<your-ip>/32 before deploying."
    )

network = NetworkStack(app, "AwsMxlHandsOnNetwork", env=env)

security = SecurityStack(
    app,
    "AwsMxlHandsOnSecurity",
    vpc=network.vpc,
    my_ip_cidr=config.ip_cidr,
    env=env,
)
security.add_dependency(network)

compute = ComputeStack(
    app,
    "AwsMxlHandsOnCompute",
    vpc=network.vpc,
    security_group=security.security_group,
    instance_role=security.instance_role,
    dcv_secret=security.dcv_secret,
    config=config,
    env=env,
)
compute.add_dependency(security)

# Exercise 10: opt-in GPU host for FlowXer. Deployed as a SECOND instance beside
# the base host (not an in-place instance_type swap), so the base host — and the
# Elastic IP export the MediaConnect stack imports — is never replaced. Only added
# when -c gpu=true, so the base `--all` deploy never spins up a GPU instance.
if config.gpu:
    gpu = ComputeStack(
        app,
        "AwsMxlHandsOnGpu",
        vpc=network.vpc,
        security_group=security.security_group,
        instance_role=security.instance_role,
        dcv_secret=security.dcv_secret,
        config=config,
        instance_type=config.gpu_instance_type,
        # Distinct id so the auto-named launch template does not collide with the
        # base host's "HostLaunchTemplate" (launch template names are unique).
        host_id="GpuHost",
        env=env,
    )
    gpu.add_dependency(security)

# Exercise 11: opt-in MediaConnect flow. Only added when -c mediaconnect=true, so
# the base `--all` deploy never provisions a billed MediaConnect flow. It pins the
# host by its Elastic IP, so it depends on the compute stack.
if config.mediaconnect:
    mediaconnect = MediaConnectStack(
        app,
        "AwsMxlHandsOnMediaConnect",
        host_eip=compute.eip_public_ip,
        config=config,
        env=env,
    )
    mediaconnect.add_dependency(compute)

app.synth()

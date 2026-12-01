"""Synthesis assertions for the stacks."""

import aws_cdk as cdk
from aws_cdk.assertions import Match, Template

from aws_mxl_hands_on.compute_stack import ComputeStack
from aws_mxl_hands_on.config import WorkshopConfig
from aws_mxl_hands_on.mediaconnect_stack import MediaConnectStack
from aws_mxl_hands_on.network_stack import NetworkStack
from aws_mxl_hands_on.security_stack import SecurityStack

_OPERATOR_IP = "203.0.113.4/32"
_CONTRIBUTOR_IP = "198.51.100.7/32"


def _build(context: dict | None = None):
    app = cdk.App(context={"ip": _OPERATOR_IP, **(context or {})})
    config = WorkshopConfig.from_app(app)
    env = cdk.Environment(account="111111111111", region=config.region)

    network = NetworkStack(app, "Net", env=env)
    security = SecurityStack(app, "Sec", vpc=network.vpc, my_ip_cidr=config.ip_cidr, env=env)
    compute = ComputeStack(
        app,
        "Comp",
        vpc=network.vpc,
        security_group=security.security_group,
        instance_role=security.instance_role,
        dcv_secret=security.dcv_secret,
        config=config,
        env=env,
    )
    return network, security, compute, config


def _build_mediaconnect(context: dict | None = None) -> Template:
    app = cdk.App(context={"ip": _OPERATOR_IP, "mediaconnect": "true", **(context or {})})
    config = WorkshopConfig.from_app(app)
    env = cdk.Environment(account="111111111111", region=config.region)
    stack = MediaConnectStack(
        app,
        "Mc",
        host_eip="203.0.113.9",
        config=config,
        env=env,
    )
    return Template.from_stack(stack)


def test_network_has_no_nat_gateway():
    network, _, _, _ = _build()
    Template.from_stack(network).resource_count_is("AWS::EC2::NatGateway", 0)


def test_sg_allows_only_ssh_from_operator_ip():
    _, security, _, _ = _build()
    template = Template.from_stack(security)
    template.has_resource_properties(
        "AWS::EC2::SecurityGroup",
        {
            "SecurityGroupIngress": Match.array_with(
                [Match.object_like({"CidrIp": _OPERATOR_IP, "FromPort": 22, "ToPort": 22})]
            )
        },
    )


def test_role_can_read_dcv_license_bucket():
    _, security, _, _ = _build()
    template = Template.from_stack(security)
    template.has_resource_properties(
        "AWS::IAM::Policy",
        {
            "PolicyDocument": Match.object_like(
                {
                    "Statement": Match.array_with(
                        [Match.object_like({"Action": "s3:GetObject", "Sid": "DcvEc2License"})]
                    )
                }
            )
        },
    )


def test_instance_requires_imdsv2():
    _, _, compute, _ = _build()
    template = Template.from_stack(compute)
    template.has_resource_properties(
        "AWS::EC2::LaunchTemplate",
        Match.object_like(
            {
                "LaunchTemplateData": Match.object_like(
                    {"MetadataOptions": Match.object_like({"HttpTokens": "required"})}
                )
            }
        ),
    )


def test_compute_has_elastic_ip():
    _, _, compute, _ = _build()
    Template.from_stack(compute).resource_count_is("AWS::EC2::EIP", 1)


def test_gpu_is_opt_in_by_default():
    # Cost guard: the base deploy must not synthesize a GPU instance.
    _, _, _, config = _build()
    assert config.gpu is False


def test_gpu_stack_is_a_second_host_with_gpu_type():
    # The GPU host reuses ComputeStack with an override type; it must not change
    # the base host (a separate stack/instance), and must carry its own EIP.
    app = cdk.App(context={"ip": _OPERATOR_IP, "gpu": "true"})
    config = WorkshopConfig.from_app(app)
    env = cdk.Environment(account="111111111111", region=config.region)
    network = NetworkStack(app, "Net", env=env)
    security = SecurityStack(app, "Sec", vpc=network.vpc, my_ip_cidr=config.ip_cidr, env=env)
    gpu = ComputeStack(
        app,
        "Gpu",
        vpc=network.vpc,
        security_group=security.security_group,
        instance_role=security.instance_role,
        dcv_secret=security.dcv_secret,
        config=config,
        instance_type=config.gpu_instance_type,
        host_id="GpuHost",
        env=env,
    )
    template = Template.from_stack(gpu)
    template.resource_count_is("AWS::EC2::EIP", 1)
    template.has_resource_properties(
        "AWS::EC2::Instance",
        Match.object_like({"InstanceType": "g4dn.xlarge"}),
    )
    # Distinct launch-template name so it does not collide with the base host's
    # "HostLaunchTemplate" (launch template names are account/region-unique).
    template.has_resource_properties(
        "AWS::EC2::LaunchTemplate",
        Match.object_like({"LaunchTemplateName": "GpuHostLaunchTemplate"}),
    )


def test_mediaconnect_is_opt_in_by_default():
    # Cost guard: the base deploy must not synthesize a billed MediaConnect flow.
    _, _, _, config = _build()
    assert config.mediaconnect is False


def test_mediaconnect_source_is_srt_listener_scoped_to_contributor():
    template = _build_mediaconnect({"contributor_cidr": _CONTRIBUTOR_IP})
    template.resource_count_is("AWS::MediaConnect::Flow", 1)
    template.has_resource_properties(
        "AWS::MediaConnect::Flow",
        Match.object_like(
            {
                "Source": Match.object_like(
                    {"Protocol": "srt-listener", "WhitelistCidr": _CONTRIBUTOR_IP}
                )
            }
        ),
    )


def test_mediaconnect_output_is_srt_listener_locked_to_host():
    template = _build_mediaconnect()
    template.has_resource_properties(
        "AWS::MediaConnect::FlowOutput",
        Match.object_like({"Protocol": "srt-listener", "CidrAllowList": ["203.0.113.9/32"]}),
    )


def test_mediaconnect_secret_role_trusts_only_mediaconnect():
    template = _build_mediaconnect()
    template.resource_count_is("AWS::SecretsManager::Secret", 1)
    template.has_resource_properties(
        "AWS::IAM::Role",
        Match.object_like(
            {
                "AssumeRolePolicyDocument": Match.object_like(
                    {
                        "Statement": Match.array_with(
                            [
                                Match.object_like(
                                    {"Principal": {"Service": "mediaconnect.amazonaws.com"}}
                                )
                            ]
                        )
                    }
                )
            }
        ),
    )


def test_mediaconnect_encryption_can_be_disabled():
    template = _build_mediaconnect({"mediaconnect_encryption": "false"})
    template.resource_count_is("AWS::SecretsManager::Secret", 0)


def test_mediaconnect_return_flow_is_opt_in():
    without = _build_mediaconnect()
    without.resource_count_is("AWS::MediaConnect::Flow", 1)
    with_return = _build_mediaconnect({"mediaconnect_return": "true"})
    with_return.resource_count_is("AWS::MediaConnect::Flow", 2)

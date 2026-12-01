"""Network layer: a minimal single-AZ VPC with one public subnet.

The hands-on host is a single instance that pulls container images over the
internet and is reached by the operator via SSH / EC2 Instance Connect. It
needs a public IP and egress, so one public subnet in one AZ is enough — no
private subnets and no NAT gateway (which would add cost for no benefit here).
"""

from aws_cdk import Stack
from aws_cdk import aws_ec2 as ec2
from constructs import Construct


class NetworkStack(Stack):
    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        self.vpc = ec2.Vpc(
            self,
            "Vpc",
            max_azs=1,
            nat_gateways=0,
            ip_addresses=ec2.IpAddresses.cidr("10.0.0.0/16"),
            subnet_configuration=[
                ec2.SubnetConfiguration(
                    name="public",
                    subnet_type=ec2.SubnetType.PUBLIC,
                    cidr_mask=24,
                )
            ],
        )

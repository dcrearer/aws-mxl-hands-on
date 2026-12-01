"""Security layer: the instance IAM role, the DCV password secret, and the
security group.

Kept separate from compute so the security posture (what the instance may do,
and who may reach it) can be reviewed on its own. Two non-obvious pieces live
here:

  * The role is granted `s3:GetObject` on `dcv-license.<region>` — how Amazon
    DCV validates its free license on EC2. Without it DCV fails to start.
  * The `ubuntu` login password (DCV uses PAM) is generated into Secrets
    Manager instead of hard-coded; the instance reads it at boot.

The only ingress is SSH (22) from the operator CIDR. Every application port
(DCV 8443, the FastAPI UIs, mediamtx) is reached over an SSH tunnel, so nothing
else is exposed.
"""

from typing import cast

from aws_cdk import Stack
from aws_cdk import aws_ec2 as ec2
from aws_cdk import aws_iam as iam
from aws_cdk import aws_secretsmanager as secretsmanager
from constructs import Construct


class SecurityStack(Stack):
    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        *,
        vpc: ec2.IVpc,
        my_ip_cidr: str,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # DCV/PAM password for the 'ubuntu' session owner. Punctuation excluded
        # so it is safe to pipe through `chpasswd` in the bootstrap script.
        self.dcv_secret = secretsmanager.Secret(
            self,
            "DcvPassword",
            description="Amazon DCV / PAM login password for the 'ubuntu' user",
            generate_secret_string=secretsmanager.SecretStringGenerator(
                password_length=24,
                exclude_punctuation=True,
            ),
        )

        self.instance_role = iam.Role(
            self,
            "InstanceRole",
            # cast: ty rejects ServicePrincipal -> IPrincipal because jsii stubs
            # name the protocol method param `_statement` vs `statement`. It is a
            # real IPrincipal at runtime; do not "simplify" this away.
            assumed_by=cast(iam.IPrincipal, iam.ServicePrincipal("ec2.amazonaws.com")),
            description="MXL hands-on host instance role",
            managed_policies=[
                iam.ManagedPolicy.from_aws_managed_policy_name("AmazonSSMManagedInstanceCore"),
            ],
        )

        # Amazon DCV free licensing on EC2: read the regional license bucket.
        self.instance_role.add_to_policy(
            iam.PolicyStatement(
                sid="DcvEc2License",
                actions=["s3:GetObject"],
                resources=[f"arn:aws:s3:::dcv-license.{self.region}/*"],
            )
        )
        self.dcv_secret.grant_read(self.instance_role)

        self.security_group = ec2.SecurityGroup(
            self,
            "HostSg",
            vpc=vpc,
            description="MXL hands-on host: SSH/EIC only; app ports via tunnel",
            allow_all_outbound=True,
        )
        self.security_group.add_ingress_rule(
            ec2.Peer.ipv4(my_ip_cidr),
            ec2.Port.tcp(22),
            "SSH / EC2 Instance Connect from the operator IP",
        )

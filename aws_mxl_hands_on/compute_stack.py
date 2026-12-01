"""Compute layer: the EC2 host itself, its block device, and its user-data.

The bootstrap script lives in assets/bootstrap.sh and is injected verbatim; the
only values CDK passes in are exported as environment variables ahead of it
(region, the DCV secret ARN, the tmpfs size), so the script stays a plain,
testable shell file.
"""

from pathlib import Path
from typing import cast

from aws_cdk import CfnOutput, Stack
from aws_cdk import aws_ec2 as ec2
from aws_cdk import aws_iam as iam
from aws_cdk import aws_secretsmanager as secretsmanager
from constructs import Construct

from aws_mxl_hands_on.config import WorkshopConfig

# Canonical's public SSM parameter for the latest Ubuntu 24.04 amd64 AMI.
# amd64 is required: every MXL hands-on image is published linux/amd64 only.
_UBUNTU_2404_AMI_SSM = (
    "/aws/service/canonical/ubuntu/server/24.04/stable/current/amd64/hvm/ebs-gp3/ami-id"
)
_BOOTSTRAP = Path(__file__).resolve().parent.parent / "assets" / "bootstrap.sh"


class ComputeStack(Stack):
    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        *,
        vpc: ec2.IVpc,
        security_group: ec2.ISecurityGroup,
        instance_role: iam.Role,
        dcv_secret: secretsmanager.Secret,
        config: WorkshopConfig,
        instance_type: str | None = None,
        host_id: str = "Host",
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # Default to the base host type; the opt-in GPU stack (ex 10) passes a
        # GPU type so it can run as a *second* host without replacing the base one.
        instance_type = instance_type or config.instance_type

        user_data = ec2.UserData.for_linux()
        user_data.add_commands(
            f'export AWS_DEFAULT_REGION="{self.region}"',
            f'export DCV_SECRET_ARN="{dcv_secret.secret_arn}"',
            f'export MXL_TMPFS_SIZE="{config.tmpfs_size}"',
        )
        user_data.add_commands(_BOOTSTRAP.read_text())

        machine_image = ec2.MachineImage.from_ssm_parameter(
            _UBUNTU_2404_AMI_SSM,
            os=ec2.OperatingSystemType.LINUX,
        )

        # host_id drives the auto-created launch template's name (e.g.
        # "HostLaunchTemplate"), which is account/region-unique — so a second
        # ComputeStack must pass a distinct id or it collides with the base host.
        self.instance = ec2.Instance(
            self,
            host_id,
            vpc=vpc,
            vpc_subnets=ec2.SubnetSelection(subnet_type=ec2.SubnetType.PUBLIC),
            instance_type=ec2.InstanceType(instance_type),
            machine_image=machine_image,
            # cast: ty rejects Role -> IRole (jsii stub param-name mismatch);
            # it is a real IRole at runtime.
            role=cast(iam.IRole, instance_role),
            security_group=security_group,
            user_data=user_data,
            # Fold a hash of the user-data into the logical id so any bootstrap
            # change forces instance replacement on `cdk deploy`. Without this,
            # user-data edits update the template but the running instance is not
            # replaced, so cloud-init never re-runs the new bootstrap.
            user_data_causes_replacement=True,
            require_imdsv2=True,
            block_devices=[
                ec2.BlockDevice(
                    device_name="/dev/sda1",
                    volume=ec2.BlockDeviceVolume.ebs(
                        config.root_volume_gb,
                        volume_type=ec2.EbsDeviceVolumeType.GP3,
                        encrypted=True,
                        delete_on_termination=True,
                    ),
                )
            ],
        )

        # A stable Elastic IP for the host. Exercise 11's MediaConnect flow
        # allow-lists the host by address, and an auto-assigned public IP changes
        # on every stop/start, so it cannot be used in a CIDR allow-list. Setting
        # instance_id auto-associates it — no separate CfnEIPAssociation needed.
        eip = ec2.CfnEIP(
            self,
            "HostEip",
            domain="vpc",
            instance_id=self.instance.instance_id,
        )
        # Ref of AWS::EC2::EIP is the public IP; exposed for the MediaConnect stack.
        self.eip_public_ip: str = eip.ref

        CfnOutput(self, "InstanceId", value=self.instance.instance_id)
        CfnOutput(self, "PublicIp", value=eip.ref)
        CfnOutput(
            self,
            "ElasticIp",
            description="Stable public IP (allow-list this /32 in MediaConnect, ex 11)",
            value=eip.ref,
        )
        CfnOutput(
            self,
            "SendSshKeyCmd",
            description="Push an ephemeral key via EC2 Instance Connect, then SSH",
            value=(
                f"aws ec2-instance-connect send-ssh-public-key --region {self.region} "
                f"--instance-id {self.instance.instance_id} --instance-os-user ubuntu "
                "--ssh-public-key file://~/.ssh/id_ed25519.pub"
            ),
        )
        CfnOutput(
            self,
            "DcvTunnelCmd",
            description="Open the DCV tunnel, then browse https://localhost:8443",
            value=(
                f"ssh -L 8443:localhost:8443 ubuntu@{self.instance.instance_public_ip} "
                "# then open https://localhost:8443"
            ),
        )
        CfnOutput(
            self,
            "DcvPasswordCmd",
            description="Fetch the generated DCV/PAM password for the 'ubuntu' user",
            value=(
                f"aws secretsmanager get-secret-value --region {self.region} "
                f"--secret-id {dcv_secret.secret_arn} --query SecretString --output text"
            ),
        )

"""Exercise 11: an AWS Elemental MediaConnect flow that fronts the host's
`mxl-srt-gateway` as a managed SRT router.

Topology (ingest / contribution path):

    contributor ──SRT caller──► MediaConnect source (srt-listener)
                                        │ fan-out, AES, allow-list
                                        ▼
                     MediaConnect output (srt-listener) ──► host gateway (caller)

MediaConnect is the stable endpoint, so it *listens* on both the source and the
output; the contributor and the host gateway are both SRT *callers*. The host is
pinned by its Elastic IP in the output's CIDR allow-list.

This stack is opt-in (`-c mediaconnect=true`) because MediaConnect is billed per
flow-hour with no free tier — it is never part of the base `--all` deploy.

CDK has no L2 for MediaConnect; these are `Cfn*` (L1) resources by necessity.

Verify on first deploy: the SRT passphrase key type is `srt-password`. If a
region/account rejects it, redeploy with `-c mediaconnect_encryption=false` to
fall back to allow-list-only SRT while you sort the key type out.
"""

from typing import cast

from aws_cdk import CfnOutput, Stack
from aws_cdk import aws_iam as iam
from aws_cdk import aws_mediaconnect as mediaconnect
from aws_cdk import aws_secretsmanager as secretsmanager
from constructs import Construct

from aws_mxl_hands_on.config import WorkshopConfig

# SRT ports the flow binds. Source is where the contributor dials in; output is
# where the host gateway dials in. Kept distinct for clarity in the lab.
_SOURCE_INGEST_PORT = 2000
_OUTPUT_PORT = 2001
_RETURN_INGEST_PORT = 2002


class MediaConnectStack(Stack):
    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        *,
        host_eip: str,
        config: WorkshopConfig,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        host_cidr = f"{host_eip}/32"
        latency = config.mediaconnect_latency_ms

        # --- SRT passphrase (optional) -------------------------------------
        # Stored in Secrets Manager; MediaConnect assumes a role to read it. The
        # same passphrase is set on the contributor's encoder and the gateway.
        self.passphrase: secretsmanager.Secret | None = None
        source_decryption = None
        output_encryption_src = None
        output_encryption_out = None
        if config.mediaconnect_encryption:
            # SRT passphrase: 10-79 chars. Exclude characters that need
            # URL-encoding so it can be pasted straight into an srt:// URL.
            self.passphrase = secretsmanager.Secret(
                self,
                "SrtPassphrase",
                description="SRT AES-256 passphrase for the MediaConnect contribution flow",
                generate_secret_string=secretsmanager.SecretStringGenerator(
                    password_length=32,
                    exclude_punctuation=True,
                ),
            )
            secret_role = iam.Role(
                self,
                "FlowSecretRole",
                # cast: jsii stub param-name mismatch on the IPrincipal protocol;
                # ServicePrincipal is a real IPrincipal at runtime (see other stacks).
                assumed_by=cast(iam.IPrincipal, iam.ServicePrincipal("mediaconnect.amazonaws.com")),
                description="Role MediaConnect assumes to read the SRT passphrase secret",
            )
            self.passphrase.grant_read(secret_role)

            # NOTE: for key_type "srt-password" MediaConnect rejects `algorithm`
            # (the cipher is implied by the passphrase length). Only static-key
            # and speke take an algorithm. Do not add one back here.
            source_decryption = mediaconnect.CfnFlow.EncryptionProperty(
                key_type="srt-password",
                role_arn=secret_role.role_arn,
                secret_arn=self.passphrase.secret_arn,
            )
            output_encryption_out = mediaconnect.CfnFlowOutput.EncryptionProperty(
                key_type="srt-password",
                role_arn=secret_role.role_arn,
                secret_arn=self.passphrase.secret_arn,
            )
            output_encryption_src = mediaconnect.CfnFlow.EncryptionProperty(
                key_type="srt-password",
                role_arn=secret_role.role_arn,
                secret_arn=self.passphrase.secret_arn,
            )

        # --- Contribution flow: contributor -> host ------------------------
        self.flow = mediaconnect.CfnFlow(
            self,
            "ContributionFlow",
            name="mxl-srt-contribution",
            source=mediaconnect.CfnFlow.SourceProperty(
                name="srt-contribution",
                protocol="srt-listener",
                # Only the contributor's IP may dial the source.
                whitelist_cidr=config.contributor_cidr,
                ingest_port=_SOURCE_INGEST_PORT,
                min_latency=latency,
                decryption=source_decryption,
            ),
        )

        # SRT-listener output the host gateway dials (as caller). Locked to the
        # host Elastic IP; the gateway's outbound UDP is already allowed by the
        # host security group, so there is no new ingress to open.
        self.output = mediaconnect.CfnFlowOutput(
            self,
            "GatewayOutput",
            flow_arn=self.flow.attr_flow_arn,
            name="to-host-gateway",
            protocol="srt-listener",
            port=_OUTPUT_PORT,
            cidr_allow_list=[host_cidr],
            min_latency=latency,
            encryption=output_encryption_out,
        )

        # --- Optional return flow: host -> MediaConnect --------------------
        self.return_flow: mediaconnect.CfnFlow | None = None
        if config.mediaconnect_return:
            # Source listens for the host gateway's egress channel (caller). The
            # host Elastic IP is the only address allowed to push the program up.
            self.return_flow = mediaconnect.CfnFlow(
                self,
                "ReturnFlow",
                name="mxl-srt-return",
                source=mediaconnect.CfnFlow.SourceProperty(
                    name="srt-program-return",
                    protocol="srt-listener",
                    whitelist_cidr=host_cidr,
                    ingest_port=_RETURN_INGEST_PORT,
                    min_latency=latency,
                    decryption=output_encryption_src,
                ),
            )

        self._outputs(config)

    def _outputs(self, config: WorkshopConfig) -> None:
        region = self.region
        flow_arn = self.flow.attr_flow_arn

        CfnOutput(self, "FlowArn", value=flow_arn)
        CfnOutput(
            self,
            "SourceIngestUrl",
            description="SRT URL the contributor (FFmpeg caller) pushes to",
            value=f"srt://{self.flow.attr_source_ingest_ip}:{_SOURCE_INGEST_PORT}",
        )
        CfnOutput(
            self,
            "StartFlowCmd",
            description="Start the flow (billing begins) before running the lab",
            value=f"aws mediaconnect start-flow --region {region} --flow-arn {flow_arn}",
        )
        CfnOutput(
            self,
            "StopFlowCmd",
            description="Stop the flow to halt per-hour billing when finished",
            value=f"aws mediaconnect stop-flow --region {region} --flow-arn {flow_arn}",
        )
        # The output's SRT listener IP is assigned by MediaConnect and is NOT a
        # CloudFormation attribute, so it must be read back with describe-flow.
        CfnOutput(
            self,
            "OutputDescribeCmd",
            description="Print the output listener IP:port the host gateway dials",
            value=(
                f"aws mediaconnect describe-flow --region {region} --flow-arn {flow_arn} "
                "--query 'Flow.Outputs[0].{Ip:ListenerAddress,Port:Port}' --output table"
            ),
        )
        if self.passphrase is not None:
            CfnOutput(
                self,
                "PassphraseCmd",
                description="Fetch the shared SRT passphrase for the contributor and gateway",
                value=(
                    f"aws secretsmanager get-secret-value --region {region} "
                    f"--secret-id {self.passphrase.secret_arn} "
                    "--query SecretString --output text"
                ),
            )
        if self.return_flow is not None:
            CfnOutput(
                self,
                "ReturnIngestUrl",
                description="SRT URL the host gateway egress channel (caller) pushes to",
                value=f"srt://{self.return_flow.attr_source_ingest_ip}:{_RETURN_INGEST_PORT}",
            )

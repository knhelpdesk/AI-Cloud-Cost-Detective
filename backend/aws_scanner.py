import json
import os
import shutil
import subprocess
from datetime import date, timedelta
from typing import Any, Dict, Iterable, List, Optional


AWS_CLI_BINARY = "aws"
AWS_CLI_TIMEOUT_SECONDS = 45
COST_EXPLORER_REGION = "us-east-1"
ENABLED_REGION_STATUSES = {"opt-in-not-required", "opted-in"}


class AwsScannerError(Exception):
    """Base exception for AWS scanning errors."""


class AwsCliNotInstalledError(AwsScannerError):
    """Raised when the AWS CLI executable is unavailable."""


class AwsCliAuthError(AwsScannerError):
    """Raised when AWS CLI credentials are missing or invalid."""


class AwsCliPermissionError(AwsScannerError):
    """Raised when IAM permissions are insufficient for a command."""


class AwsRoleAssumptionError(AwsScannerError):
    """Raised when the configured cross-account role cannot be assumed."""


class AwsRegionNotEnabledError(AwsScannerError):
    """Raised when a requested region is not enabled for the selected account."""


class AwsCliCommandError(AwsScannerError):
    """Raised when an AWS CLI command fails for a non-auth reason."""


def _ensure_aws_cli_available() -> None:
    if shutil.which(AWS_CLI_BINARY) is None:
        raise AwsCliNotInstalledError(
            "AWS CLI is not installed. Install it from https://docs.aws.amazon.com/cli/ and try again."
        )


def _build_cli_env(auth_env: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    cli_env = os.environ.copy()
    cli_env["AWS_PAGER"] = ""
    cli_env["AWS_CLI_AUTO_PROMPT"] = "off"

    if auth_env:
        cli_env.update(auth_env)

    return cli_env


def _is_auth_error(stderr_lower: str) -> bool:
    auth_markers = (
        "unable to locate credentials",
        "the security token included in the request is invalid",
        "invalidclienttokenid",
        "expiredtoken",
        "access key id you provided does not exist",
        "could not be found",
        "profile could not be found",
    )
    return any(marker in stderr_lower for marker in auth_markers)


def _is_permission_error(stderr_lower: str) -> bool:
    permission_markers = (
        "accessdenied",
        "access denied",
        "not authorized",
        "unauthorizedoperation",
        "is not authorized to perform",
    )
    return any(marker in stderr_lower for marker in permission_markers)


def _run_aws_cli(command: List[str], *, auth_env: Optional[Dict[str, str]] = None) -> Any:
    _ensure_aws_cli_available()

    try:
        result = subprocess.run(
            [AWS_CLI_BINARY, *command],
            capture_output=True,
            text=True,
            check=False,
            timeout=AWS_CLI_TIMEOUT_SECONDS,
            env=_build_cli_env(auth_env),
        )
    except subprocess.TimeoutExpired as exc:
        raise AwsCliCommandError("AWS CLI command timed out.") from exc
    except FileNotFoundError as exc:
        raise AwsCliNotInstalledError(
            "AWS CLI is not installed. Install it from https://docs.aws.amazon.com/cli/ and try again."
        ) from exc

    if result.returncode != 0:
        stderr = (result.stderr or "").strip()
        stderr_lower = stderr.lower()

        if _is_auth_error(stderr_lower):
            raise AwsCliAuthError(
                "AWS credentials are not configured or are no longer valid. Run 'aws configure' or refresh your environment credentials."
            )

        if _is_permission_error(stderr_lower):
            raise AwsCliPermissionError(stderr or "AWS CLI permission denied.")

        raise AwsCliCommandError(stderr or "AWS CLI command failed.")

    output = result.stdout.strip()
    if not output:
        return {}

    try:
        return json.loads(output)
    except json.JSONDecodeError as exc:
        raise AwsCliCommandError("AWS CLI returned invalid JSON output.") from exc


def _try_run_aws_cli(
    command: List[str],
    *,
    auth_env: Optional[Dict[str, str]] = None,
    ignore_markers: Iterable[str] = (),
) -> Any:
    try:
        return _run_aws_cli(command, auth_env=auth_env)
    except (AwsCliCommandError, AwsCliPermissionError) as exc:
        message = str(exc).lower()
        if any(marker.lower() in message for marker in ignore_markers):
            return None
        raise


def _tags_to_dict(tags: Any) -> Dict[str, str]:
    if tags is None:
        return {}

    if isinstance(tags, dict):
        return {str(key): "" if value is None else str(value) for key, value in tags.items()}

    normalized: Dict[str, str] = {}
    if isinstance(tags, list):
        for tag in tags:
            if not isinstance(tag, dict):
                continue
            key = tag.get("Key", tag.get("key"))
            if key is None:
                continue
            value = tag.get("Value", tag.get("value"))
            normalized[str(key)] = "" if value is None else str(value)
    return normalized


def _resource_name(resource_id: Optional[str], tags: Dict[str, str]) -> str:
    return tags.get("Name") or resource_id or "Unnamed resource"


def _normalize_bucket_region(location_constraint: Optional[str]) -> str:
    if not location_constraint:
        return "us-east-1"
    if location_constraint == "EU":
        return "eu-west-1"
    return location_constraint


def assume_role(role_arn: str, *, external_id: Optional[str] = None) -> Dict[str, str]:
    session_name = f"ai-cloud-cost-detective-{date.today().strftime('%Y%m%d')}"
    command = [
        "sts",
        "assume-role",
        "--role-arn",
        role_arn,
        "--role-session-name",
        session_name,
        "--duration-seconds",
        "3600",
        "--output",
        "json",
    ]
    if external_id:
        command.extend(["--external-id", external_id])

    try:
        response = _run_aws_cli(command)
    except (AwsCliAuthError, AwsCliPermissionError, AwsCliCommandError) as exc:
        raise AwsRoleAssumptionError(
            f"Unable to assume the configured AWS role '{role_arn}'. {exc}"
        ) from exc

    credentials = response.get("Credentials") or {}
    access_key_id = credentials.get("AccessKeyId")
    secret_access_key = credentials.get("SecretAccessKey")
    session_token = credentials.get("SessionToken")

    if not access_key_id or not secret_access_key or not session_token:
        raise AwsRoleAssumptionError(
            "AWS STS assume-role did not return a complete set of temporary credentials."
        )

    return {
        "AWS_ACCESS_KEY_ID": access_key_id,
        "AWS_SECRET_ACCESS_KEY": secret_access_key,
        "AWS_SESSION_TOKEN": session_token,
        "AWS_DEFAULT_REGION": COST_EXPLORER_REGION,
    }


def get_caller_account_id(auth_env: Dict[str, str]) -> str:
    response = _run_aws_cli(
        ["sts", "get-caller-identity", "--output", "json"],
        auth_env=auth_env,
    )
    account_id = response.get("Account")
    if not account_id:
        raise AwsCliCommandError("AWS STS caller identity did not include an account id.")
    return str(account_id)


def list_enabled_regions(auth_env: Dict[str, str]) -> List[Dict[str, str]]:
    response = _run_aws_cli(
        [
            "ec2",
            "describe-regions",
            "--all-regions",
            "--region",
            COST_EXPLORER_REGION,
            "--output",
            "json",
        ],
        auth_env=auth_env,
    )
    regions: List[Dict[str, str]] = []
    for region in response.get("Regions", []):
        name = region.get("RegionName")
        status = region.get("OptInStatus")
        if name and status in ENABLED_REGION_STATUSES:
            regions.append(
                {
                    "name": str(name),
                    "opt_in_status": str(status),
                }
            )

    return sorted(regions, key=lambda item: item["name"])


def get_active_services(
    auth_env: Dict[str, str],
    *,
    target_account_id: str,
    caller_account_id: str,
) -> List[Dict[str, Any]]:
    start_date = date.today().replace(day=1).isoformat()
    end_date = (date.today() + timedelta(days=1)).isoformat()
    command = [
        "ce",
        "get-cost-and-usage",
        "--region",
        COST_EXPLORER_REGION,
        "--time-period",
        f"Start={start_date},End={end_date}",
        "--granularity",
        "MONTHLY",
        "--metrics",
        "UnblendedCost",
        "--group-by",
        "Type=DIMENSION,Key=SERVICE",
        "--output",
        "json",
    ]

    if caller_account_id != target_account_id:
        command.extend(
            [
                "--filter",
                json.dumps(
                    {
                        "Dimensions": {
                            "Key": "LINKED_ACCOUNT",
                            "Values": [target_account_id],
                        }
                    }
                ),
            ]
        )

    response = _run_aws_cli(command, auth_env=auth_env)
    aggregated_costs: Dict[str, Dict[str, Any]] = {}

    for period in response.get("ResultsByTime", []):
        for group in period.get("Groups", []):
            keys = group.get("Keys") or []
            if not keys:
                continue

            service_name = str(keys[0])
            amount_text = (
                group.get("Metrics", {})
                .get("UnblendedCost", {})
                .get("Amount", "0")
            )
            unit = (
                group.get("Metrics", {})
                .get("UnblendedCost", {})
                .get("Unit", "USD")
            )

            try:
                amount = float(amount_text)
            except (TypeError, ValueError):
                amount = 0.0

            if amount <= 0:
                continue

            current = aggregated_costs.setdefault(
                service_name,
                {
                    "service_name": service_name,
                    "unblended_cost": 0.0,
                    "unit": unit,
                },
            )
            current["unblended_cost"] += amount

    return sorted(
        (
            {
                "service_name": service["service_name"],
                "unblended_cost": round(float(service["unblended_cost"]), 2),
                "unit": service["unit"],
            }
            for service in aggregated_costs.values()
        ),
        key=lambda item: item["unblended_cost"],
        reverse=True,
    )


def _get_rds_tags(db_instance_arn: Optional[str], region: str, auth_env: Dict[str, str]) -> Dict[str, str]:
    if not db_instance_arn:
        return {}

    response = _run_aws_cli(
        [
            "rds",
            "list-tags-for-resource",
            "--resource-name",
            db_instance_arn,
            "--region",
            region,
            "--output",
            "json",
        ],
        auth_env=auth_env,
    )
    return _tags_to_dict(response.get("TagList"))


def _get_lambda_tags(function_arn: Optional[str], region: str, auth_env: Dict[str, str]) -> Dict[str, str]:
    if not function_arn:
        return {}

    response = _run_aws_cli(
        [
            "lambda",
            "list-tags",
            "--resource",
            function_arn,
            "--region",
            region,
            "--output",
            "json",
        ],
        auth_env=auth_env,
    )
    return _tags_to_dict(response.get("Tags"))


def _get_load_balancer_tags(load_balancer_arn: Optional[str], region: str, auth_env: Dict[str, str]) -> Dict[str, str]:
    if not load_balancer_arn:
        return {}

    response = _run_aws_cli(
        [
            "elbv2",
            "describe-tags",
            "--resource-arns",
            load_balancer_arn,
            "--region",
            region,
            "--output",
            "json",
        ],
        auth_env=auth_env,
    )
    descriptions = response.get("TagDescriptions") or []
    if not descriptions:
        return {}
    return _tags_to_dict(descriptions[0].get("Tags"))


def _get_s3_bucket_tags(bucket_name: str, auth_env: Dict[str, str]) -> Dict[str, str]:
    response = _try_run_aws_cli(
        [
            "s3api",
            "get-bucket-tagging",
            "--bucket",
            bucket_name,
            "--output",
            "json",
        ],
        auth_env=auth_env,
        ignore_markers=("nosuchtagset",),
    )
    if response is None:
        return {}
    return _tags_to_dict(response.get("TagSet"))


def _get_ecs_tags(resource_arn: Optional[str], region: str, auth_env: Dict[str, str]) -> Dict[str, str]:
    if not resource_arn:
        return {}

    response = _run_aws_cli(
        [
            "ecs",
            "list-tags-for-resource",
            "--resource-arn",
            resource_arn,
            "--region",
            region,
            "--output",
            "json",
        ],
        auth_env=auth_env,
    )
    return _tags_to_dict(response.get("tags"))


def _get_elasticache_tags(resource_arn: Optional[str], region: str, auth_env: Dict[str, str]) -> Dict[str, str]:
    if not resource_arn:
        return {}

    response = _run_aws_cli(
        [
            "elasticache",
            "list-tags-for-resource",
            "--resource-name",
            resource_arn,
            "--region",
            region,
            "--output",
            "json",
        ],
        auth_env=auth_env,
    )
    return _tags_to_dict(response.get("TagList"))


def _get_dynamodb_tags(resource_arn: Optional[str], region: str, auth_env: Dict[str, str]) -> Dict[str, str]:
    if not resource_arn:
        return {}

    response = _run_aws_cli(
        [
            "dynamodb",
            "list-tags-of-resource",
            "--resource-arn",
            resource_arn,
            "--region",
            region,
            "--output",
            "json",
        ],
        auth_env=auth_env,
    )
    return _tags_to_dict(response.get("Tags"))


def _scan_ec2(region: str, auth_env: Dict[str, str]) -> List[Dict[str, Any]]:
    resources: List[Dict[str, Any]] = []

    instances_response = _run_aws_cli(
        ["ec2", "describe-instances", "--region", region, "--output", "json"],
        auth_env=auth_env,
    )
    for reservation in instances_response.get("Reservations", []):
        for instance in reservation.get("Instances", []):
            tags = _tags_to_dict(instance.get("Tags"))
            instance_id = instance.get("InstanceId")
            resources.append(
                {
                    "service": "EC2",
                    "resource_type": "ec2-instance",
                    "resource_id": instance_id,
                    "name": _resource_name(instance_id, tags),
                    "region": region,
                    "configuration": {
                        "instance_type": instance.get("InstanceType"),
                        "state": (instance.get("State") or {}).get("Name"),
                        "platform_details": instance.get("PlatformDetails"),
                        "launch_time": instance.get("LaunchTime"),
                        "availability_zone": (instance.get("Placement") or {}).get("AvailabilityZone"),
                        "private_ip_address": instance.get("PrivateIpAddress"),
                        "public_ip_address": instance.get("PublicIpAddress"),
                        "vpc_id": instance.get("VpcId"),
                        "subnet_id": instance.get("SubnetId"),
                        "ebs_optimized": instance.get("EbsOptimized"),
                    },
                    "tags": tags,
                }
            )

    volumes_response = _run_aws_cli(
        ["ec2", "describe-volumes", "--region", region, "--output", "json"],
        auth_env=auth_env,
    )
    for volume in volumes_response.get("Volumes", []):
        tags = _tags_to_dict(volume.get("Tags"))
        volume_id = volume.get("VolumeId")
        attachments = volume.get("Attachments") or []
        resources.append(
            {
                "service": "EC2",
                "resource_type": "ebs-volume",
                "resource_id": volume_id,
                "name": _resource_name(volume_id, tags),
                "region": region,
                "configuration": {
                    "state": volume.get("State"),
                    "size_gib": volume.get("Size"),
                    "volume_type": volume.get("VolumeType"),
                    "iops": volume.get("Iops"),
                    "throughput": volume.get("Throughput"),
                    "encrypted": volume.get("Encrypted"),
                    "multi_attach_enabled": volume.get("MultiAttachEnabled"),
                    "attachments_count": len(attachments),
                    "attached_instance_ids": [item.get("InstanceId") for item in attachments if item.get("InstanceId")],
                },
                "tags": tags,
            }
        )

    addresses_response = _run_aws_cli(
        ["ec2", "describe-addresses", "--region", region, "--output", "json"],
        auth_env=auth_env,
    )
    for address in addresses_response.get("Addresses", []):
        tags = _tags_to_dict(address.get("Tags"))
        allocation_id = address.get("AllocationId") or address.get("PublicIp")
        resources.append(
            {
                "service": "EC2",
                "resource_type": "elastic-ip",
                "resource_id": allocation_id,
                "name": _resource_name(allocation_id, tags),
                "region": region,
                "configuration": {
                    "public_ip": address.get("PublicIp"),
                    "domain": address.get("Domain"),
                    "association_id": address.get("AssociationId"),
                    "instance_id": address.get("InstanceId"),
                    "network_interface_id": address.get("NetworkInterfaceId"),
                },
                "tags": tags,
            }
        )

    return resources


def _scan_rds(region: str, auth_env: Dict[str, str]) -> List[Dict[str, Any]]:
    response = _run_aws_cli(
        ["rds", "describe-db-instances", "--region", region, "--output", "json"],
        auth_env=auth_env,
    )
    resources: List[Dict[str, Any]] = []

    for db_instance in response.get("DBInstances", []):
        arn = db_instance.get("DBInstanceArn")
        tags = _get_rds_tags(arn, region, auth_env)
        identifier = db_instance.get("DBInstanceIdentifier")
        resources.append(
            {
                "service": "RDS",
                "resource_type": "rds-instance",
                "resource_id": identifier,
                "name": _resource_name(identifier, tags),
                "region": region,
                "configuration": {
                    "engine": db_instance.get("Engine"),
                    "engine_version": db_instance.get("EngineVersion"),
                    "instance_class": db_instance.get("DBInstanceClass"),
                    "status": db_instance.get("DBInstanceStatus"),
                    "allocated_storage_gib": db_instance.get("AllocatedStorage"),
                    "storage_type": db_instance.get("StorageType"),
                    "multi_az": db_instance.get("MultiAZ"),
                    "publicly_accessible": db_instance.get("PubliclyAccessible"),
                    "storage_encrypted": db_instance.get("StorageEncrypted"),
                },
                "tags": tags,
            }
        )

    return resources


def _scan_s3(region: str, auth_env: Dict[str, str]) -> List[Dict[str, Any]]:
    response = _run_aws_cli(["s3api", "list-buckets", "--output", "json"], auth_env=auth_env)
    resources: List[Dict[str, Any]] = []

    for bucket in response.get("Buckets", []):
        bucket_name = bucket.get("Name")
        if not bucket_name:
            continue

        location_response = _run_aws_cli(
            [
                "s3api",
                "get-bucket-location",
                "--bucket",
                bucket_name,
                "--output",
                "json",
            ],
            auth_env=auth_env,
        )
        bucket_region = _normalize_bucket_region(location_response.get("LocationConstraint"))
        if bucket_region != region:
            continue

        tags = _get_s3_bucket_tags(bucket_name, auth_env)
        resources.append(
            {
                "service": "S3",
                "resource_type": "s3-bucket",
                "resource_id": bucket_name,
                "name": bucket_name,
                "region": bucket_region,
                "configuration": {
                    "creation_date": bucket.get("CreationDate"),
                    "bucket_region": bucket_region,
                },
                "tags": tags,
            }
        )

    return resources


def _scan_elbv2(region: str, auth_env: Dict[str, str]) -> List[Dict[str, Any]]:
    response = _run_aws_cli(
        ["elbv2", "describe-load-balancers", "--region", region, "--output", "json"],
        auth_env=auth_env,
    )
    resources: List[Dict[str, Any]] = []

    for load_balancer in response.get("LoadBalancers", []):
        arn = load_balancer.get("LoadBalancerArn")
        tags = _get_load_balancer_tags(arn, region, auth_env)
        resource_id = load_balancer.get("LoadBalancerName")
        resources.append(
            {
                "service": "Elastic Load Balancing",
                "resource_type": "load-balancer",
                "resource_id": resource_id,
                "name": _resource_name(resource_id, tags),
                "region": region,
                "configuration": {
                    "type": load_balancer.get("Type"),
                    "scheme": load_balancer.get("Scheme"),
                    "state": (load_balancer.get("State") or {}).get("Code"),
                    "ip_address_type": load_balancer.get("IpAddressType"),
                    "vpc_id": load_balancer.get("VpcId"),
                    "availability_zones": [
                        zone.get("ZoneName")
                        for zone in load_balancer.get("AvailabilityZones", [])
                        if zone.get("ZoneName")
                    ],
                },
                "tags": tags,
            }
        )

    return resources


def _scan_lambda(region: str, auth_env: Dict[str, str]) -> List[Dict[str, Any]]:
    response = _run_aws_cli(
        ["lambda", "list-functions", "--region", region, "--output", "json"],
        auth_env=auth_env,
    )
    resources: List[Dict[str, Any]] = []

    for function in response.get("Functions", []):
        arn = function.get("FunctionArn")
        tags = _get_lambda_tags(arn, region, auth_env)
        resource_id = function.get("FunctionName")
        resources.append(
            {
                "service": "Lambda",
                "resource_type": "lambda-function",
                "resource_id": resource_id,
                "name": _resource_name(resource_id, tags),
                "region": region,
                "configuration": {
                    "runtime": function.get("Runtime"),
                    "memory_size_mb": function.get("MemorySize"),
                    "timeout_seconds": function.get("Timeout"),
                    "architectures": function.get("Architectures"),
                    "package_type": function.get("PackageType"),
                    "last_modified": function.get("LastModified"),
                },
                "tags": tags,
            }
        )

    return resources


def _scan_ecs(region: str, auth_env: Dict[str, str]) -> List[Dict[str, Any]]:
    list_response = _run_aws_cli(
        ["ecs", "list-clusters", "--region", region, "--output", "json"],
        auth_env=auth_env,
    )
    cluster_arns = list_response.get("clusterArns") or []
    if not cluster_arns:
        return []

    describe_response = _run_aws_cli(
        [
            "ecs",
            "describe-clusters",
            "--clusters",
            *cluster_arns,
            "--include",
            "STATISTICS",
            "SETTINGS",
            "--region",
            region,
            "--output",
            "json",
        ],
        auth_env=auth_env,
    )
    resources: List[Dict[str, Any]] = []

    for cluster in describe_response.get("clusters", []):
        arn = cluster.get("clusterArn")
        tags = _get_ecs_tags(arn, region, auth_env)
        resource_id = cluster.get("clusterName")
        statistics = {
            item.get("name"): item.get("value")
            for item in cluster.get("statistics", [])
            if item.get("name")
        }
        settings = {
            item.get("name"): item.get("value")
            for item in cluster.get("settings", [])
            if item.get("name")
        }
        resources.append(
            {
                "service": "ECS",
                "resource_type": "ecs-cluster",
                "resource_id": resource_id,
                "name": _resource_name(resource_id, tags),
                "region": region,
                "configuration": {
                    "status": cluster.get("status"),
                    "running_tasks_count": cluster.get("runningTasksCount"),
                    "pending_tasks_count": cluster.get("pendingTasksCount"),
                    "active_services_count": cluster.get("activeServicesCount"),
                    "registered_container_instances_count": cluster.get(
                        "registeredContainerInstancesCount"
                    ),
                    "capacity_providers": cluster.get("capacityProviders"),
                    "statistics": statistics,
                    "settings": settings,
                },
                "tags": tags,
            }
        )

    return resources


def _scan_eks(region: str, auth_env: Dict[str, str]) -> List[Dict[str, Any]]:
    list_response = _run_aws_cli(
        ["eks", "list-clusters", "--region", region, "--output", "json"],
        auth_env=auth_env,
    )
    cluster_names = list_response.get("clusters") or []
    resources: List[Dict[str, Any]] = []

    for cluster_name in cluster_names:
        describe_response = _run_aws_cli(
            [
                "eks",
                "describe-cluster",
                "--name",
                cluster_name,
                "--region",
                region,
                "--output",
                "json",
            ],
            auth_env=auth_env,
        )
        cluster = describe_response.get("cluster") or {}
        tags = _tags_to_dict(cluster.get("tags"))
        resource_id = cluster.get("name")
        resources.append(
            {
                "service": "EKS",
                "resource_type": "eks-cluster",
                "resource_id": resource_id,
                "name": _resource_name(resource_id, tags),
                "region": region,
                "configuration": {
                    "status": cluster.get("status"),
                    "version": cluster.get("version"),
                    "platform_version": cluster.get("platformVersion"),
                    "endpoint_public_access": (cluster.get("resourcesVpcConfig") or {}).get(
                        "endpointPublicAccess"
                    ),
                    "endpoint_private_access": (cluster.get("resourcesVpcConfig") or {}).get(
                        "endpointPrivateAccess"
                    ),
                    "subnet_ids": (cluster.get("resourcesVpcConfig") or {}).get("subnetIds"),
                    "security_group_ids": (cluster.get("resourcesVpcConfig") or {}).get(
                        "securityGroupIds"
                    ),
                },
                "tags": tags,
            }
        )

    return resources


def _scan_dynamodb(region: str, auth_env: Dict[str, str]) -> List[Dict[str, Any]]:
    list_response = _run_aws_cli(
        ["dynamodb", "list-tables", "--region", region, "--output", "json"],
        auth_env=auth_env,
    )
    table_names = list_response.get("TableNames") or []
    resources: List[Dict[str, Any]] = []

    for table_name in table_names:
        describe_response = _run_aws_cli(
            [
                "dynamodb",
                "describe-table",
                "--table-name",
                table_name,
                "--region",
                region,
                "--output",
                "json",
            ],
            auth_env=auth_env,
        )
        table = describe_response.get("Table") or {}
        tags = _get_dynamodb_tags(table.get("TableArn"), region, auth_env)
        resource_id = table.get("TableName")
        resources.append(
            {
                "service": "DynamoDB",
                "resource_type": "dynamodb-table",
                "resource_id": resource_id,
                "name": _resource_name(resource_id, tags),
                "region": region,
                "configuration": {
                    "table_status": table.get("TableStatus"),
                    "billing_mode": (table.get("BillingModeSummary") or {}).get("BillingMode"),
                    "table_class": (table.get("TableClassSummary") or {}).get("TableClass"),
                    "item_count": table.get("ItemCount"),
                    "table_size_bytes": table.get("TableSizeBytes"),
                },
                "tags": tags,
            }
        )

    return resources


def _scan_elasticache(region: str, auth_env: Dict[str, str]) -> List[Dict[str, Any]]:
    response = _run_aws_cli(
        [
            "elasticache",
            "describe-cache-clusters",
            "--show-cache-node-info",
            "--region",
            region,
            "--output",
            "json",
        ],
        auth_env=auth_env,
    )
    resources: List[Dict[str, Any]] = []

    for cluster in response.get("CacheClusters", []):
        arn = cluster.get("ARN")
        tags = _get_elasticache_tags(arn, region, auth_env)
        resource_id = cluster.get("CacheClusterId")
        resources.append(
            {
                "service": "ElastiCache",
                "resource_type": "elasticache-cluster",
                "resource_id": resource_id,
                "name": _resource_name(resource_id, tags),
                "region": region,
                "configuration": {
                    "engine": cluster.get("Engine"),
                    "engine_version": cluster.get("EngineVersion"),
                    "node_type": cluster.get("CacheNodeType"),
                    "num_cache_nodes": cluster.get("NumCacheNodes"),
                    "status": cluster.get("CacheClusterStatus"),
                    "replication_group_id": cluster.get("ReplicationGroupId"),
                    "preferred_availability_zone": cluster.get("PreferredAvailabilityZone"),
                },
                "tags": tags,
            }
        )

    return resources


SCANNER_HANDLERS = {
    "ec2": _scan_ec2,
    "rds": _scan_rds,
    "s3": _scan_s3,
    "elbv2": _scan_elbv2,
    "lambda": _scan_lambda,
    "ecs": _scan_ecs,
    "eks": _scan_eks,
    "dynamodb": _scan_dynamodb,
    "elasticache": _scan_elasticache,
}

SERVICE_TO_SCANNERS = {
    "Amazon Elastic Compute Cloud - Compute": {"ec2"},
    "EC2 - Other": {"ec2"},
    "Amazon Elastic Block Store": {"ec2"},
    "Amazon Relational Database Service": {"rds"},
    "Amazon Simple Storage Service": {"s3"},
    "Amazon Elastic Load Balancing": {"elbv2"},
    "AWS Lambda": {"lambda"},
    "Amazon Elastic Container Service": {"ecs"},
    "Amazon Elastic Kubernetes Service": {"eks"},
    "Amazon ElastiCache": {"elasticache"},
    "Amazon DynamoDB": {"dynamodb"},
}


def scan_resources_for_services(
    auth_env: Dict[str, str],
    *,
    account_id: str,
    account_name: str,
    region: str,
    active_services: List[Dict[str, Any]],
) -> Dict[str, Any]:
    scanner_keys = set()
    unsupported_services = []
    for service in active_services:
        service_name = service.get("service_name")
        mapped_scanners = SERVICE_TO_SCANNERS.get(str(service_name))
        if mapped_scanners:
            scanner_keys.update(mapped_scanners)
        elif service_name:
            unsupported_services.append(str(service_name))

    resources: List[Dict[str, Any]] = []
    warnings: List[str] = []
    scanned_service_keys: List[str] = []

    for scanner_key in sorted(scanner_keys):
        handler = SCANNER_HANDLERS[scanner_key]
        try:
            scanned_resources = handler(region, auth_env)
            for resource in scanned_resources:
                resource["account_id"] = account_id
                resource["account_name"] = account_name
            resources.extend(scanned_resources)
            scanned_service_keys.append(scanner_key)
        except AwsCliPermissionError as exc:
            warnings.append(
                f"Skipped {scanner_key} resource discovery due to insufficient IAM permissions: {exc}"
            )

    for service_name in unsupported_services:
        warnings.append(
            f"Active billed service '{service_name}' does not have a dedicated resource scanner yet."
        )

    return {
        "account_id": account_id,
        "account_name": account_name,
        "region": region,
        "active_services": active_services,
        "scanned_services": scanned_service_keys,
        "warnings": warnings,
        "resource_count": len(resources),
        "resources": resources,
    }

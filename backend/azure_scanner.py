import json
import shutil
import subprocess
from typing import Any, Dict, List, Optional


AZURE_CLI_BINARY = "az"
AZURE_CLI_TIMEOUT_SECONDS = 30


class AzureScannerError(Exception):
    """Base exception for Azure CLI scanning errors."""


class AzureCliNotInstalledError(AzureScannerError):
    """Raised when the Azure CLI executable is unavailable."""


class AzureCliAuthError(AzureScannerError):
    """Raised when Azure CLI authentication is missing or expired."""


class ResourceGroupNotFoundError(AzureScannerError):
    """Raised when the requested resource group cannot be found."""


class AzureCliCommandError(AzureScannerError):
    """Raised when an Azure CLI command fails for a non-auth reason."""


def _ensure_azure_cli_available() -> None:
    if shutil.which(AZURE_CLI_BINARY) is None:
        raise AzureCliNotInstalledError(
            "Azure CLI is not installed. Install it from https://aka.ms/azure-cli and try again."
        )


def _run_azure_cli(command: List[str], *, resource_group: Optional[str] = None) -> Any:
    _ensure_azure_cli_available()

    try:
        result = subprocess.run(
            [AZURE_CLI_BINARY, *command],
            capture_output=True,
            text=True,
            check=False,
            timeout=AZURE_CLI_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired as exc:
        raise AzureCliCommandError("Azure CLI command timed out.") from exc
    except FileNotFoundError as exc:
        raise AzureCliNotInstalledError(
            "Azure CLI is not installed. Install it from https://aka.ms/azure-cli and try again."
        ) from exc

    if result.returncode != 0:
        stderr = (result.stderr or "").strip()
        stderr_lower = stderr.lower()

        if "az login" in stderr_lower or "subscription" in stderr_lower:
            raise AzureCliAuthError(
                "Azure CLI is not logged in. Run 'az login' and try again."
            )

        if resource_group and (
            "resourcegroupnotfound" in stderr_lower
            or "could not be found" in stderr_lower
            or "was not found" in stderr_lower
        ):
            raise ResourceGroupNotFoundError(
                f"Resource group '{resource_group}' does not exist or is not accessible."
            )

        raise AzureCliCommandError(stderr or "Azure CLI command failed.")

    output = result.stdout.strip()
    if not output:
        return []

    try:
        return json.loads(output)
    except json.JSONDecodeError as exc:
        raise AzureCliCommandError("Azure CLI returned invalid JSON output.") from exc


def _normalize_sku(sku: Any) -> Optional[Dict[str, Any]]:
    if sku is None:
        return None

    if isinstance(sku, str):
        return {"name": sku}

    if isinstance(sku, dict):
        normalized_sku = {
            "name": sku.get("name"),
            "tier": sku.get("tier"),
            "size": sku.get("size"),
            "family": sku.get("family"),
            "capacity": sku.get("capacity"),
        }
        return {key: value for key, value in normalized_sku.items() if value is not None} or None

    return {"value": sku}


def _normalize_resource(resource: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "type": resource.get("type"),
        "name": resource.get("name"),
        "location": resource.get("location"),
        "sku": _normalize_sku(resource.get("sku")),
        "tags": resource.get("tags") or {},
    }


def list_resource_groups() -> List[Dict[str, Any]]:
    groups = _run_azure_cli(["group", "list", "-o", "json"])
    return [
        {
            "name": group.get("name"),
            "location": group.get("location"),
            "id": group.get("id"),
            "tags": group.get("tags") or {},
        }
        for group in groups
    ]


def analyze_resource_group(resource_group: str) -> dict[str, Any]:
    group_name = resource_group.strip()
    known_groups = list_resource_groups()

    if not any(group.get("name", "").lower() == group_name.lower() for group in known_groups):
        raise ResourceGroupNotFoundError(
            f"Resource group '{group_name}' does not exist or is not accessible."
        )

    resources = _run_azure_cli(
        ["resource", "list", "--resource-group", group_name, "-o", "json"],
        resource_group=group_name,
    )
    normalized_resources = [_normalize_resource(resource) for resource in resources]

    return {
        "resource_group": group_name,
        "resource_count": len(normalized_resources),
        "resources": normalized_resources,
    }

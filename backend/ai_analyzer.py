import json
import os
from typing import Any, Dict, List

from dotenv import load_dotenv
from openai import OpenAI


load_dotenv()

OPENAI_MODEL = "gpt-4o"


class AiAnalyzerError(Exception):
    """Base exception for AI analysis errors."""


class MissingOpenAIKeyError(AiAnalyzerError):
    """Raised when OPENAI_API_KEY is not configured."""


class OpenAIRequestError(AiAnalyzerError):
    """Raised when the OpenAI API request fails."""


class OpenAIResponseError(AiAnalyzerError):
    """Raised when the OpenAI response cannot be parsed."""


def _build_system_prompt() -> str:
    return (
        "You are a senior AWS cloud cost optimization consultant. "
        "Analyze AWS resources for over-provisioning, unused or idle services, orphaned infrastructure, "
        "misconfigurations, storage inefficiencies, and cost optimization opportunities. "
        "Be conservative and do not invent pricing data, utilization data, or savings. "
        "Use only the provided AWS account, region, active service, warning, and resource data. "
        "If evidence is weak, clearly say that confidence is limited. "
        "When suggesting AWS CLI commands, prefer safe, resource-scoped commands and avoid destructive deletes unless the risk is clearly stated."
    )


def _build_user_prompt(
    account_id: str,
    account_name: str,
    region: str,
    active_services: List[Dict[str, Any]],
    resources: List[Dict[str, Any]],
    warnings: List[str],
) -> str:
    active_service_snapshot = json.dumps(active_services, indent=2)
    resource_snapshot = json.dumps(resources, indent=2)
    warning_text = json.dumps(warnings, indent=2)

    return (
        f"Analyze the following AWS account for cloud cost risks and optimization opportunities.\n\n"
        f"Account ID: {account_id}\n"
        f"Account Name: {account_name}\n"
        f"Region: {region}\n\n"
        "Return a structured cost analysis with:\n"
        "- a concise executive summary\n"
        "- issues with severity high, medium, or low\n"
        "- an issue type for each finding chosen from over-provisioned, unused, misconfigured, orphaned, storage-inefficiency, or optimization-opportunity\n"
        "- estimated monthly savings in USD\n"
        "- actionable AWS CLI fix commands\n\n"
        "Each issue must identify the affected AWS account, region, service, and resource when possible. "
        "If you do not have enough evidence to quantify savings, set the numeric field to null and explain the uncertainty.\n\n"
        f"Active billed services ({len(active_services)} total):\n{active_service_snapshot}\n\n"
        f"Scan warnings:\n{warning_text}\n\n"
        f"Resources discovered ({len(resources)} total):\n{resource_snapshot}"
    )


def _analysis_schema() -> Dict[str, Any]:
    return {
        "type": "json_schema",
        "json_schema": {
            "name": "aws_cost_analysis",
            "strict": True,
            "schema": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "summary": {"type": "string"},
                    "issues": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "properties": {
                                "title": {"type": "string"},
                                "issue_type": {
                                    "type": "string",
                                    "enum": [
                                        "over-provisioned",
                                        "unused",
                                        "misconfigured",
                                        "orphaned",
                                        "storage-inefficiency",
                                        "optimization-opportunity",
                                    ],
                                },
                                "severity": {
                                    "type": "string",
                                    "enum": ["high", "medium", "low"],
                                },
                                "account_id": {"type": "string"},
                                "region": {"type": "string"},
                                "service": {"type": "string"},
                                "resource_name": {"type": "string"},
                                "resource_type": {"type": "string"},
                                "finding": {"type": "string"},
                                "recommendation": {"type": "string"},
                                "estimated_monthly_savings_usd": {
                                    "type": ["number", "null"]
                                },
                                "fix_command": {"type": ["string", "null"]},
                            },
                            "required": [
                                "title",
                                "issue_type",
                                "severity",
                                "account_id",
                                "region",
                                "service",
                                "resource_name",
                                "resource_type",
                                "finding",
                                "recommendation",
                                "estimated_monthly_savings_usd",
                                "fix_command",
                            ],
                        },
                    },
                    "estimated_savings": {
                        "type": "object",
                        "additionalProperties": False,
                        "properties": {
                            "currency": {"type": "string"},
                            "estimated_monthly_savings_range_usd": {"type": "string"},
                            "confidence": {
                                "type": "string",
                                "enum": ["high", "medium", "low"],
                            },
                            "basis": {"type": "string"},
                        },
                        "required": [
                            "currency",
                            "estimated_monthly_savings_range_usd",
                            "confidence",
                            "basis",
                        ],
                    },
                    "actionable_fix_commands": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "properties": {
                                "title": {"type": "string"},
                                "command": {"type": "string"},
                                "reason": {"type": "string"},
                                "risk_level": {
                                    "type": "string",
                                    "enum": ["low", "medium", "high"],
                                },
                            },
                            "required": [
                                "title",
                                "command",
                                "reason",
                                "risk_level",
                            ],
                        },
                    },
                },
                "required": [
                    "summary",
                    "issues",
                    "estimated_savings",
                    "actionable_fix_commands",
                ],
            },
        },
    }


def analyze_resources(
    resources: List[Dict[str, Any]],
    *,
    account_id: str,
    account_name: str,
    region: str,
    active_services: List[Dict[str, Any]],
    warnings: List[str],
) -> Dict[str, Any]:
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise MissingOpenAIKeyError(
            "OPENAI_API_KEY is not set. Add it to your environment before running analysis."
        )

    client = OpenAI(api_key=api_key)

    try:
        response = client.chat.completions.create(
            model=OPENAI_MODEL,
            temperature=0.2,
            response_format=_analysis_schema(),
            messages=[
                {"role": "system", "content": _build_system_prompt()},
                {
                    "role": "user",
                    "content": _build_user_prompt(
                        account_id,
                        account_name,
                        region,
                        active_services,
                        resources,
                        warnings,
                    ),
                },
            ],
        )
    except Exception as exc:
        raise OpenAIRequestError(
            "OpenAI cost analysis request failed. Check your API key, model access, and network connectivity."
        ) from exc

    if not response.choices:
        raise OpenAIResponseError("OpenAI returned no choices for the analysis request.")

    message = response.choices[0].message
    content = message.content
    if not content:
        raise OpenAIResponseError("OpenAI returned an empty analysis response.")

    try:
        parsed_analysis = json.loads(content)
    except json.JSONDecodeError as exc:
        raise OpenAIResponseError("OpenAI returned invalid JSON for the analysis.") from exc

    return {
        "model": OPENAI_MODEL,
        **parsed_analysis,
    }
